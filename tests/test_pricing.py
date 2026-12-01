"""T1, T2 de docs/TESTS.md (spec 7.1, 7.2, 9.7; ACL-12, ACL-13)."""
import pytest

from parlaypro.pricing import compute_fair, devig, poisson_cdf, solve_lambda, unders_from_lambda

P = 1e-4      # ±0.01 puntos
L = 1e-3


def test_devig_h2h_chelsea():
    (ph, pd, pa), ov = devig((3.55, 3.95, 2.05))
    assert ov == pytest.approx(1.0227, abs=1e-4)
    assert (ph, pd, pa) == (pytest.approx(0.2754, abs=P), pytest.approx(0.2476, abs=P), pytest.approx(0.4770, abs=P))
    assert 1 - ph == pytest.approx(0.7246, abs=P)
    assert 1 - pa == pytest.approx(0.5230, abs=P)


@pytest.mark.parametrize("odds,idx,no_win", [
    ((3.90, 3.70, 1.98), 2, 0.5105),
    ((3.60, 3.60, 2.12), 2, 0.5408),
    ((3.70, 3.95, 1.98), 0, 0.7372),
])
def test_devig_no_gana(odds, idx, no_win):
    probs, _ = devig(odds)
    assert 1 - probs[idx] == pytest.approx(no_win, abs=P)


def test_devig_totals():
    (_, pu), ov = devig((1.83, 2.07))
    assert ov == pytest.approx(1.0295, abs=1e-4) and pu == pytest.approx(0.4692, abs=P)
    (_, pu), ov = devig((1.98, 1.92))
    assert ov == pytest.approx(1.0259, abs=1e-4) and pu == pytest.approx(0.5077, abs=P)


def test_devig_rechaza_cuotas_invalidas():
    with pytest.raises(ValueError):
        devig((1.0, 2.0))


def test_tabla_lambda_2_6():
    assert [round(100 * poisson_cdf(k, 2.6), 1) for k in (2, 3, 4)] == [51.8, 73.6, 87.7]


@pytest.mark.parametrize("line,over,under,lam,u25,u35,u45", [
    (2.5, 1.83, 2.07, 2.801, 0.4692, 0.6917, 0.8475),     # spec 9.1
    (2.75, 1.98, 1.92, 2.878, 0.4510, 0.6744, 0.8353),    # spec 9.3 (asiática)
    (2.25, 2.10, 1.80, 2.286, 0.5998, 0.8022, 0.9179),    # ACL-12
    (3.0, 2.05, 1.85, 3.069, 0.4080, 0.6318, 0.8036),     # ACL-12 línea entera
    (3.5, 1.50, 2.70, 4.413, 0.1836, 0.3571, 0.5486),     # ACL-13 U3.5 directo
])
def test_lambda_y_unders(line, over, under, lam, u25, u35, u45):
    fp = compute_fair(None, (line, over, under))
    assert fp.lam == pytest.approx(lam, abs=L)
    assert fp.main_line == line
    assert (fp.p_u25, fp.p_u35, fp.p_u45) == (pytest.approx(u25, abs=P), pytest.approx(u35, abs=P),
                                              pytest.approx(u45, abs=P))


def test_linea_principal_se_usa_directa():
    out = unders_from_lambda(4.0, 3.5, 0.40)
    assert out["u35"] == 0.40


def test_overround_alto():
    fp = compute_fair((2.00, 3.20, 3.50), None)
    assert fp.overround_h2h == pytest.approx(1.0982, abs=1e-4)
    assert "overround_alto" in fp.flags
    assert "overround_alto" not in compute_fair((3.55, 3.95, 2.05), None).flags


def test_lambda_fuera_de_rango():
    assert solve_lambda(2.5, 0.999, 0.2, 6.0) is None
    assert "lambda_sin_solucion" in compute_fair(None, (2.5, 1000.0, 1.0005)).flags


def test_fair_completo_chelsea():
    fp = compute_fair((3.55, 3.95, 2.05), (2.5, 1.83, 2.07))
    assert fp.for_pick("no_home") == pytest.approx(0.7246, abs=P)
    assert fp.for_pick("u35") == pytest.approx(0.6917, abs=P)
