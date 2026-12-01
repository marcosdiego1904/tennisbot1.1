"""Configuración, BD y formato de horas (M0)."""
from datetime import datetime, timezone

import pytest

from parlaypro.config import load_config
from parlaypro.db import Database
from parlaypro.timeutil import et_at, fmt_kickoff, fmt_take, monday_of

UTC = timezone.utc


def test_config_carga_y_falla_si_falta_clave():
    cfg = load_config()
    assert cfg.edge.min_edge_pts == 2.0 and cfg.risk.initial_bankroll_usd == 500.0
    assert cfg.leagues.epl.kalshi_game_series == "KXEPLGAME"
    with pytest.raises(AttributeError):
        _ = cfg.edge.no_existe
    with pytest.raises(KeyError):
        load_config(overrides={"edge.no_existe": 1})
    assert load_config(overrides={"edge.min_edge_pts": 3}).edge.min_edge_pts == 3


def test_bd_migracion_idempotente(tmp_path):
    p = tmp_path / "x.db"
    Database(p).close()
    db = Database(p)
    assert db.one("SELECT COUNT(*) n FROM settings")["n"] == 0
    db.close()


def test_formato_horas():
    k = datetime(2026, 12, 5, 12, 30, tzinfo=UTC)
    assert fmt_kickoff(k) == "sáb 5 dic 07:30 ET"
    assert fmt_take(datetime(2026, 12, 4, 18, 2, tzinfo=UTC)) == "4 dic 13:02 ET"
    assert et_at(k.date(), "10:00") == datetime(2026, 12, 5, 15, 0, tzinfo=UTC)
    assert monday_of(k.date()).isoformat() == "2026-11-30"
