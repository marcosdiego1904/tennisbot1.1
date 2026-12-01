"""T3, T4, T5 de docs/TESTS.md (spec 7.3–7.7; ACL-14..16)."""
import pytest

from parlaypro.edge import (EdgeParams, apply_adjustment, contracts_available_at, edge_pts, evaluate_leg, fee_c,
                            max_price, order_fee_usd, walk_book)
from parlaypro.models import BookLevel, PrevContext
from tests.helpers import FEE_SPEC, FEE_TOTALS_REAL, leg

E = 0.02
PRM = EdgeParams()


@pytest.mark.parametrize("price,fee", [(50, 1.75), (70, 1.47), (80, 1.12), (90, 0.63), (67, 1.548), (48, 1.747),
                                       (72, 1.411), (87, 0.792), (88, 0.739), (66, 1.571)])
def test_fee_taker(price, fee):
    assert fee_c(price, 0.07) == pytest.approx(fee, abs=0.005)


@pytest.mark.parametrize("price,fee", [(67, 0.387), (64, 0.403), (70, 0.368)])
def test_fee_maker_spec(price, fee):
    assert fee_c(price, 0.0175) == pytest.approx(fee, abs=0.005)


@pytest.mark.parametrize("n,price,coef,usd", [(44, 67, 0.0175, 0.18), (15, 50, 0.07, 0.27), (1, 50, 0.07, 0.02),
                                              (100, 50, 0.07, 1.75), (10, 90, 0.07, 0.07)])
def test_order_fee(n, price, coef, usd):
    assert order_fee_usd(n, price, coef) == usd


P_CHELSEA = 0.724551


def chelsea_routes(fees=FEE_SPEC):
    return {
        "direct_no": [leg(66, 70, fees)],
        "draw_plus_opp": [leg(None, 23, fees, side="yes"), leg(None, 48, fees, side="yes")],
    }


def test_chelsea_9_1():
    ev = evaluate_leg("no_home", P_CHELSEA, 0, chelsea_routes(), PRM, minutes_to_kickoff=1100,
                      yes_ask_sum_1x2=105)
    assert ev.route == "direct_no"
    assert ev.chosen.ask_cost_c == pytest.approx(71.47, abs=E)
    assert ev.alternative.ask_cost_c == pytest.approx(73.99, abs=E)
    assert ev.edge_taker == pytest.approx(0.99, abs=E)
    assert ev.order_type == "limite" and ev.limit_price_c == 67
    assert ev.edge_limit == pytest.approx(5.08, abs=E)
    assert ev.max_price_limit_c == 70 and ev.max_price_taker_c == 68
    assert "libro_caro" not in ev.flags
    assert ev.cost_c == pytest.approx(67.387, abs=0.005)


def test_libro_caro_solo_limite():
    ev = evaluate_leg("no_home", P_CHELSEA, 0, chelsea_routes(), PRM, minutes_to_kickoff=1100, yes_ask_sum_1x2=106)
    assert "libro_caro" in ev.flags and ev.order_type == "limite"


def test_max_prices_bordes():
    assert edge_pts(P_CHELSEA, 70, fee_c(70, 0.0175)) == pytest.approx(2.09, abs=E)
    assert edge_pts(P_CHELSEA, 71, fee_c(71, 0.0175)) == pytest.approx(1.09, abs=E)
    assert edge_pts(P_CHELSEA, 69, fee_c(69, 0.07)) == pytest.approx(1.96, abs=E)
    assert max_price(P_CHELSEA, 0.07, 2.0) == 68


@pytest.mark.parametrize("fees,p,ask,bid,edge_t,edge_l", [
    (FEE_SPEC, 0.46917, 48, None, -2.82, None),
    (FEE_SPEC, 0.84752, 87, None, -3.04, None),
    (FEE_SPEC, 0.69168, 72, 69, -4.24, -1.19),
    (FEE_TOTALS_REAL, 0.69168, 72, 69, -4.24, -0.83),
])
def test_unders_chelsea(fees, p, ask, bid, edge_t, edge_l):
    ev = evaluate_leg("u35", p, 0, {"direct_no": [leg(bid, ask, fees)]}, PRM, minutes_to_kickoff=1100)
    assert ev.edge_taker == pytest.approx(edge_t, abs=E)
    if edge_l is None:
        assert ev.edge_limit is None
    else:
        assert ev.edge_limit == pytest.approx(edge_l, abs=E)
    assert ev.order_type == "ninguna"


def test_arsenal_dia_antes_9_2():
    ev = evaluate_leg("no_away", 0.51051, 0, {"direct_no": [leg(48, 50)]}, PRM, minutes_to_kickoff=1440)
    assert ev.edge_taker == pytest.approx(-0.70, abs=E)
    assert ev.edge_limit == pytest.approx(1.61, abs=E)
    assert ev.order_type == "ninguna"


def test_arsenal_alineaciones_mercado_7_7_3():
    ev = evaluate_leg("no_away", 0.54083, 0, {"direct_no": [leg(48, 50, size=15)]}, PRM, minutes_to_kickoff=75,
                      in_lineup_window=True, prev=PrevContext(p_fair=0.51051, ask_c=50))
    assert ev.order_type == "mercado" and ev.exec_price_c == 50
    assert ev.edge_taker == pytest.approx(2.33, abs=E)
    assert ev.max_price_taker_c == 50
    assert ev.contracts_available == 15
    assert ev.cost_c == pytest.approx(51.75, abs=0.005)


def test_sin_movimiento_kalshi_movio_no_es_mercado():
    ev = evaluate_leg("no_away", 0.54083, 0, {"direct_no": [leg(48, 50)]}, PRM, minutes_to_kickoff=75,
                      in_lineup_window=True, prev=PrevContext(p_fair=0.51051, ask_c=48))
    assert ev.order_type == "limite"


def test_libro_caro_gana_a_7_7_3():
    ev = evaluate_leg("no_away", 0.54083, 0, {"direct_no": [leg(48, 50)]}, PRM, minutes_to_kickoff=75,
                      in_lineup_window=True, prev=PrevContext(0.51051, 50), yes_ask_sum_1x2=106)
    assert ev.order_type == "limite"


@pytest.mark.parametrize("fees,edge_l,max_l", [(FEE_SPEC, 3.04, 65), (FEE_TOTALS_REAL, 3.44, 65)])
def test_dortmund_u35_9_3(fees, edge_l, max_l):
    ev = evaluate_leg("u35", 0.674439, 0, {"direct_no": [leg(63, 66, fees)]}, PRM, minutes_to_kickoff=1100)
    assert ev.edge_taker == pytest.approx(-0.13, abs=E)
    assert ev.order_type == "limite" and ev.limit_price_c == 64
    assert ev.edge_limit == pytest.approx(edge_l, abs=E)
    assert ev.max_price_limit_c == max_l and ev.max_price_taker_c == 63


def test_u45_caro():
    ev = evaluate_leg("u45", 0.83531, 0, {"direct_no": [leg(None, 88)]}, PRM, minutes_to_kickoff=1100)
    assert ev.edge_taker == pytest.approx(-5.21, abs=E)


def test_reglas_sueltas():
    # spread 1¢ y edge al ask ≥ 2 → mercado
    ev = evaluate_leg("u25", 0.60, 0, {"direct_no": [leg(54, 55)]}, PRM, minutes_to_kickoff=500)
    assert ev.order_type == "mercado"
    # spread 2¢ → límite a bid + 1 = ask − 1
    ev = evaluate_leg("u25", 0.60, 0, {"direct_no": [leg(53, 55)]}, PRM, minutes_to_kickoff=500)
    assert ev.order_type == "limite" and ev.limit_price_c == 54
    # edge > 10 → sospechoso
    ev = evaluate_leg("u25", 0.80, 0, {"direct_no": [leg(60, 62)]}, PRM, minutes_to_kickoff=500)
    assert "edge_sospechoso" in ev.flags
    # T−9 min → sin orden
    ev = evaluate_leg("u25", 0.60, 0, {"direct_no": [leg(54, 55)]}, PRM, minutes_to_kickoff=9)
    assert ev.order_type == "ninguna" and "menos_10_min" in ev.flags


def test_ruta_b_mas_barata():
    routes = {"direct_no": [leg(70, 78)], "draw_plus_opp": [leg(22, 23, side="yes"), leg(47, 48, side="yes")]}
    ev = evaluate_leg("no_home", 0.80, 0, routes, PRM, minutes_to_kickoff=500)
    assert ev.route == "draw_plus_opp"
    assert ev.order_type == "mercado" and ev.exec_price_c == 71


def test_sin_precio_ejecutable():
    assert evaluate_leg("u25", 0.6, 0, {"direct_no": [leg(None, None)]}, PRM, minutes_to_kickoff=500) is None


def test_profundidad():
    lv = [BookLevel(70, 10), BookLevel(71, 10), BookLevel(72, 20)]
    assert walk_book(lv, 25) == pytest.approx(70.8)
    assert walk_book(lv, 100) is None
    assert contracts_available_at([BookLevel(50, 15), BookLevel(51, 40)], 50, 50, 15) == 15
    assert contracts_available_at([], 50, 50, 15) == 15
    assert contracts_available_at([], 49, 50, 15) == 0


def test_ajuste():
    assert apply_adjustment(3, "lesión", 5) == (True, "")
    assert apply_adjustment(6, "x", 5) == (False, "el mercado sabe algo")
    assert apply_adjustment(-2, "", 5) == (False, "falta el motivo")
    ev = evaluate_leg("u25", 0.50, 3, {"direct_no": [leg(40, 41)]}, PRM, minutes_to_kickoff=500)
    assert ev.p_final == pytest.approx(0.53)
