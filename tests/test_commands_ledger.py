"""Comandos (8.5), bankroll y pausa (9.6, ACL-25), exposición (ACL-18) y CSV (RF-17)."""
import asyncio
from datetime import datetime, timezone

from parlaypro.commands import Command, Commands, parse
from parlaypro.config import load_config
from parlaypro.db import Database
from parlaypro.ledger import export_csv, is_paused, set_bankroll, week_bankroll
from parlaypro.timeutil import iso

UTC = timezone.utc
TZ = "America/New_York"


def test_parse():
    assert parse("/apostado 17 44 67 limite") == Command("apostado", (17, 44.0, 67.0, "limite"))
    assert parse("/apostado 17 44 67") == Command("apostado", (17, 44.0, 67.0, None))
    assert parse("/ajuste 17 -2.5 lesión de Saka") == Command("ajuste", (17, -2.5, "lesión de Saka"))
    assert parse("/alias Atlético = Atletico Madrid") == Command("alias", ("Atlético", "Atletico Madrid"))
    assert parse("/bankroll 500") == Command("bankroll", (500.0,))
    assert parse("/hoy@ParlayProBot") == Command("hoy", ())
    assert isinstance(parse("/apostado diecisiete"), str)
    assert isinstance(parse("/foo"), str)
    assert isinstance(parse("hola"), str)


def test_bankroll_pausa_y_reanudar():
    db = Database(":memory:")
    now = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)
    set_bankroll(db, 2300, now, TZ, 0.20)
    res = set_bankroll(db, 1840, now, TZ, 0.20)
    assert res["entered_pause"] and is_paused(db) and res["peak"] == 2300
    res = set_bankroll(db, 1900, now, TZ, 0.20)
    assert res["resumed"] and not is_paused(db) and res["peak"] == 2300
    res = set_bankroll(db, 2500, now, TZ, 0.20)
    assert res["peak"] == 2500


def test_bankroll_del_lunes():
    db = Database(":memory:")
    mon = datetime(2026, 11, 30, 15, 0, tzinfo=UTC)
    wed = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)
    set_bankroll(db, 2150, mon, TZ, 0.2)
    set_bankroll(db, 1990, wed, TZ, 0.2)
    assert week_bankroll(db, wed, TZ) == 2150


def test_comando_bankroll_y_pausa_alerta():
    db = Database(":memory:")
    cfg = load_config()
    sent = []

    async def send(a):
        sent.append(a)
        return True

    now = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)
    c = Commands(db, cfg, lambda: now, send_alert=send)
    asyncio.run(c.handle("/bankroll 2300"))
    out = asyncio.run(c.handle("/bankroll 1840"))
    assert "Pausa activa" in out and sent and sent[0].type == "PAUSA" and "20.0 %" in sent[0].text


def _fixture_with_bet(db):
    now = datetime(2026, 12, 4, 18, 2, tzinfo=UTC)
    fid = db.upsert_fixture(league="epl", home="Chelsea", away="Liverpool", kickoff=datetime(2026, 12, 5, 12, 30, tzinfo=UTC),
                            oddsapi_event_id="e1", oddsapi_home="Chelsea", oddsapi_away="Liverpool", is_knockout=False)
    fair = db.run("INSERT INTO fair_price(fixture_id, taken_at, created_at) VALUES(?,?,?)", (fid, iso(now), iso(now)))
    cand = db.ensure_candidate(fid, "no_home", now)
    db.update_candidate(cand["id"], fair_price_id=fair, p_fair=0.724551, p_final=0.724551, state="alertado",
                        order_type="limite", route="direct_no")
    return fid, cand["id"], now


def test_apostado_exposicion_y_csv():
    db = Database(":memory:")
    cfg = load_config()
    fid, cid, now = _fixture_with_bet(db)
    set_bankroll(db, 2000, now, TZ, 0.2)
    c = Commands(db, cfg, lambda: now)
    out = asyncio.run(c.handle(f"/apostado {cid} 44 67"))
    assert "comisión $0.18" in out and "límite" in out      # sin mercado en BD → FeeModel por defecto (¼)
    csv_text = export_csv(db, TZ)
    header, row = csv_text.strip().splitlines()[:2]
    assert header.startswith("Fecha,Partido,Pick,Single/combo")
    assert '05/12,Chelsea–Liverpool,Chelsea no gana,Single,"72.46 % (Pinnacle, 04/12 13:02 ET)",0,72.46 %,67¢ × 44,Límite,$0.18' in row


def test_descartar_y_ajuste_sin_motivo():
    db = Database(":memory:")
    cfg = load_config()
    fid, cid, now = _fixture_with_bet(db)
    c = Commands(db, cfg, lambda: now)
    assert "motivo" in asyncio.run(c.handle(f"/ajuste {cid} +2"))
    asyncio.run(c.handle(f"/descartar {cid} no me fío"))
    assert db.candidate(cid)["state"] == "descartado" and db.candidate(cid)["manual_final"] == 1
