"""Tabla de transiciones de ACL-24 (spec 8.2, RF-13)."""
from parlaypro.state import transition


def t(current, edge, order="limite", blockers=(), minutes=500, manual=False):
    return transition(current, manual_final=manual, best_edge=edge, order_type=order, blockers=blockers,
                      minutes_to_kickoff=minutes)


def test_nuevo():
    assert (t(None, -2, "ninguna").state, t(None, -2, "ninguna").alert) == ("descartado", None)
    assert (t(None, 1.6, "ninguna").state, t(None, 1.6, "ninguna").alert) == ("vigilancia", "VIGILAR")
    assert (t(None, 5.1).state, t(None, 5.1).alert) == ("alertado", "APOSTAR")


def test_sube_y_baja():
    assert t("vigilancia", 2.3, "mercado").alert == "APOSTAR"
    assert t("descartado", 2.3, "mercado").alert == "APOSTAR"     # descarte automático es re-evaluable
    tr = t("alertado", 1.0, "ninguna")
    assert (tr.state, tr.alert) == ("vigilancia", None)            # 9.2: silencioso
    assert t("vigilancia", 1.0, "ninguna").alert is None


def test_finales():
    assert t("apostado", 9).state == "apostado" and t("apostado", 9).alert is None
    assert t("descartado", 9, manual=True).state == "descartado"
    assert t("caducado", 9).alert is None


def test_corte_10_min():
    tr = t("alertado", 4, minutes=9)
    assert (tr.state, tr.alert) == ("caducado", None)
    assert t(None, 4, minutes=9).alert is None


def test_bloqueos():
    tr = t(None, 8, blockers={"match_dudoso"})
    assert (tr.state, tr.alert) == ("vigilancia", "REVISAR")
    tr = t(None, 3, blockers={"tope_diario"})
    assert (tr.state, tr.alert, tr.reasons) == ("vigilancia", "VIGILAR", ("tope_diario",))
    assert t(None, 3, blockers={"pausa"}).alert == "VIGILAR"
