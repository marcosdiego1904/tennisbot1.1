"""Planificador (5.3, 8.1, ACL-26/27) y presupuesto (RNF-02)."""
from datetime import datetime, timedelta, timezone

from parlaypro.config import load_config
from parlaypro.scheduler import FixtureInfo, budget_allows, group_kickoffs, plan_jobs

UTC = timezone.utc
CFG = load_config()
LEAGUES = list(CFG.leagues.keys())
K = datetime(2026, 12, 5, 12, 30, tzinfo=UTC)       # sáb 07:30 ET
F = [FixtureInfo(1, "epl", K), FixtureInfo(2, "epl", K + timedelta(minutes=20)),
     FixtureInfo(3, "epl", K + timedelta(hours=3))]


def keys(now, watch=frozenset(), active=frozenset()):
    return [j.key for j in plan_jobs(now, F, set(watch), set(active), CFG, leagues=LEAGUES)]


def test_dia_antes_a_T_menos_18():
    assert not any(k.startswith("dayb:") for k in keys(K - timedelta(hours=18, minutes=1)))
    assert "dayb:epl:2026-12-05" in keys(K - timedelta(hours=18))


def test_barrido_lunes_y_jueves():
    thu = datetime(2026, 12, 3, 15, 0, tzinfo=UTC)      # jueves 10:00 ET
    assert "sweep:epl:2026-12-03" in keys(thu)
    assert not any(k.startswith("sweep") for k in keys(thu + timedelta(days=1)))


def test_alineaciones_agrupadas_y_recordatorio():
    w = {1, 2}
    ks = keys(K - timedelta(minutes=75), watch=w)
    assert sum(k.startswith("lineup:epl:") for k in ks) == 1          # 1 y 2 agrupados (≤ 30 min)
    assert any(k.startswith("kpoll:1:") for k in ks)
    assert "reminder:1" in keys(K - timedelta(minutes=77), watch=w)
    assert "reminder:1" not in keys(K - timedelta(minutes=74), watch=w)
    assert any(k.endswith(":62") for k in keys(K - timedelta(minutes=62), watch=w))
    assert len(group_kickoffs(F, 30)) == 2


def test_corte_y_sin_kpoll_tras_T10():
    ks = keys(K - timedelta(minutes=10), watch={1}, active={1})
    assert "cutoff:1" in ks and not any(k.startswith("kpoll:1:") for k in ks)


def test_presupuesto():
    assert budget_allows("barrido", None, 40)
    assert budget_allows("barrido", 41, 40)
    assert not budget_allows("barrido", 39, 40) and not budget_allows("dia_antes", 39, 40)
    assert budget_allows("alineaciones", 39, 40)
    assert not budget_allows("alineaciones", 0, 40) and not budget_allows("alineaciones", 1, 40)


def test_creditos_semana_tipo():
    """Semana con ~10 partidos por liga en 2 días: barridos (2×6×2) + día antes (12 liga-días×2) ≤ 125/semana."""
    fixtures, fid = [], 0
    base = datetime(2026, 12, 5, 12, 30, tzinfo=UTC)
    for lg in LEAGUES:
        for day in (0, 1):
            for h in range(5):
                fid += 1
                fixtures.append(FixtureInfo(fid, lg, base + timedelta(days=day, hours=h * 2)))
    seen, credits = set(), 0
    t = datetime(2026, 11, 30, 5, 0, tzinfo=UTC)
    while t < base + timedelta(days=2):
        for j in plan_jobs(t, fixtures, set(), set(), CFG, leagues=LEAGUES):
            if j.key not in seen:
                seen.add(j.key)
                credits += 2 if j.kind in ("sweep", "dayb", "lineup") else 0
        t += timedelta(minutes=10)
    assert credits <= 125
