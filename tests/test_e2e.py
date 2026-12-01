"""T10: simulaciones de punta a punta de la sección 9 con reloj y clientes falsos."""
import asyncio
import io
from datetime import datetime, timedelta, timezone

import pytest

from parlaypro.app import Runner
from parlaypro.commands import Commands
from parlaypro.config import load_config
from parlaypro.db import Database
from parlaypro.ledger import set_bankroll
from parlaypro.models import OddsEvent
from parlaypro.notifier import Notifier
from parlaypro.__main__ import seed_aliases
from tests.fakes import FakeClock, FakeKalshi, FakeOdds, market

UTC = timezone.utc
KICK_91 = datetime(2026, 12, 5, 12, 30, tzinfo=UTC)          # sáb 5 dic 07:30 ET
CLOSE_91 = (KICK_91 + timedelta(hours=48)).isoformat().replace("+00:00", "Z")

EXPECTED_91 = """🎯 APOSTAR — Chelsea no gana (No en ¿Ganará Chelsea?)
Chelsea–Liverpool · Premier · sáb 5 dic 07:30 ET
Precio justo: 72.5 % (Pinnacle de-vig, toma 4 dic 13:02 ET)
Ajuste: 0 · Prob final: 72.5 %
Kalshi No: bid 66¢ / ask 70¢ · spread 4¢ · vol 24 h 18.400
Ruta: No directo (71.5¢ al ask) más barata que empate+Liverpool (74.0¢)
Orden: LÍMITE a 67¢ · edge neto +5.1
No pagar más de: 70¢ con límite / 68¢ cruzando el spread
Stake: 1.5 % = $30 → 44 contratos
Flags: ninguno
/apostado {id} 44 67   /descartar {id}"""


def build(clock, events, overrides=None):
    cfg = load_config(overrides=overrides)
    db = Database(":memory:")
    seed_aliases(db)
    kalshi, odds = FakeKalshi(clock), FakeOdds(clock, events)
    notifier = Notifier(db, None, clock, out=io.StringIO())
    runner = Runner(cfg, db, kalshi, odds, notifier, clock)
    commands = Commands(db, cfg, clock, reevaluate=runner.reevaluate_fixture, rematch=runner.rematch_all,
                        send_alert=notifier.send)
    return cfg, db, kalshi, odds, notifier, runner, commands


def chelsea_setup(clock, overrides=None):
    ev = OddsEvent("e_chelie", "soccer_epl", KICK_91, "Chelsea", "Liverpool")
    cfg, db, kalshi, odds, notifier, runner, commands = build(clock, [ev], overrides)
    E, T = "KXEPLGAME-26DEC05CFCLFC", "KXEPLTOTAL-26DEC05CFCLFC"
    kalshi.game = [
        market(f"{E}-CFC", E, 30, 34, sub="Chelsea", close=CLOSE_91, vol=18400, uuid="u-cfc"),
        market(f"{E}-LFC", E, 46, 48, sub="Liverpool", close=CLOSE_91, uuid="u-lfc"),
        market(f"{E}-TIE", E, 21, 23, sub="Tie", close=CLOSE_91),
    ]
    kalshi.total = [
        market(f"{T}-3", T, 52, 53, floor=2.5, close=CLOSE_91),      # No bid 47 / ask 48 (spread 1)
        market(f"{T}-4", T, 28, 31, floor=3.5, close=CLOSE_91),      # No bid 69 / ask 72
        market(f"{T}-5", T, 13, 15, floor=4.5, close=CLOSE_91),      # No ask 87
    ]
    odds.prices["e_chelie"] = {"h2h": (3.55, 3.95, 2.05), "totals": (2.5, 1.83, 2.07)}
    set_bankroll(db, 2000, clock(), cfg.timezone_display, cfg.risk.pause_drawdown)
    return cfg, db, kalshi, odds, notifier, runner, commands


def test_9_1_partido_completo():
    clock = FakeClock(datetime(2026, 12, 4, 18, 2, tzinfo=UTC))          # vie 4 dic 13:02 ET
    cfg, db, kalshi, odds, notifier, runner, commands = chelsea_setup(clock)
    asyncio.run(runner.take("epl", "dia_antes"))
    apostar = [a for a in notifier.sent if a.type == "APOSTAR"]
    assert len(apostar) == 1
    cid = apostar[0].candidate_id
    assert apostar[0].text == EXPECTED_91.format(id=cid)
    # con la comisión real de totales (maker 0) U3.5 queda en vigilancia (TESTS T4.2)
    vig = [a for a in notifier.sent if a.type == "VIGILAR"]
    assert [db.candidate(a.candidate_id)["pick"] for a in vig] == ["u35"]
    assert db.candidate(cid)["state"] == "alertado"

    reply = asyncio.run(commands.handle(f"/apostado {cid} 44 67 limite"))
    assert "comisión $0.18" in reply
    bet = db.one("SELECT * FROM bet")
    assert bet["fee_paid_usd"] == 0.18 and db.candidate(cid)["state"] == "apostado"

    # Ventana de alineaciones: Pinnacle se mueve, Kalshi No ask 72 → sin alerta nueva (paso 10)
    n = len(notifier.sent)
    clock.set(KICK_91 - timedelta(minutes=75))
    odds.prices["e_chelie"]["h2h"] = (3.70, 3.95, 1.98)
    kalshi.game[0] = market(kalshi.game[0]["ticker"], kalshi.game[0]["event_ticker"], 28, 32, sub="Chelsea",
                            close=CLOSE_91, vol=18400, uuid="u-cfc")
    asyncio.run(runner.take("epl", "alineaciones"))
    assert [a.type for a in notifier.sent[n:] if a.type == "APOSTAR"] == []


def test_9_1_con_fee_de_la_spec_solo_una_alerta():
    clock = FakeClock(datetime(2026, 12, 4, 18, 2, tzinfo=UTC))
    _, db, _, _, notifier, runner, _ = chelsea_setup(clock, {"fees.quadratic": {"taker": 0.07, "maker": 0.0175}})
    asyncio.run(runner.take("epl", "dia_antes"))
    assert [a.type for a in notifier.sent] == ["APOSTAR"]


def test_9_1_reinicio_sin_duplicados():
    clock = FakeClock(datetime(2026, 12, 4, 18, 31, tzinfo=UTC))         # dayb vence a T−18 h = 18:30Z
    cfg, db, kalshi, odds, notifier, runner, _ = chelsea_setup(clock)
    asyncio.run(runner.tick())       # calendario + día antes
    asyncio.run(runner.tick())
    kinds = [a.type for a in notifier.sent]
    assert kinds.count("APOSTAR") == 1 and odds.odds_calls == 1
    runner2 = Runner(cfg, db, kalshi, odds, Notifier(db, None, clock, out=io.StringIO()), clock)
    asyncio.run(runner2.tick())
    assert odds.odds_calls == 1 and runner2.notifier.sent == []


def test_corte_10_min():
    clock = FakeClock(KICK_91 - timedelta(minutes=9))
    _, db, _, _, notifier, runner, _ = chelsea_setup(clock)
    asyncio.run(runner.take("epl", "alineaciones"))
    assert [a for a in notifier.sent if a.type == "APOSTAR"] == []


def test_9_2_alineaciones_mercado_y_profundidad():
    kick = datetime(2026, 12, 6, 16, 30, tzinfo=UTC)                     # dom 6 dic 11:30 ET
    close = (kick + timedelta(hours=48)).isoformat().replace("+00:00", "Z")
    clock = FakeClock(kick - timedelta(hours=24))
    ev = OddsEvent("e_totars", "soccer_epl", kick, "Tottenham Hotspur", "Arsenal")
    cfg, db, kalshi, odds, notifier, runner, _ = build(clock, [ev])
    set_bankroll(db, 2000, clock(), cfg.timezone_display, 0.2)
    E = "KXEPLGAME-26DEC06TOTARS"

    def book(ars_yes_bid, ars_yes_ask):
        kalshi.game = [market(f"{E}-TOT", E, 24, 25, sub="Tottenham", close=close),
                       market(f"{E}-ARS", E, ars_yes_bid, ars_yes_ask, sub="Arsenal", close=close, yes_bid_size=15),
                       market(f"{E}-TIE", E, 26, 27, sub="Tie", close=close)]

    book(50, 52)                                                         # No bid 48 / ask 50
    odds.prices["e_totars"] = {"h2h": (3.90, 3.70, 1.98)}
    asyncio.run(runner.take("epl", "dia_antes"))
    assert [a.type for a in notifier.sent] == ["VIGILAR"]

    clock.set(kick - timedelta(minutes=75))
    odds.prices["e_totars"] = {"h2h": (3.60, 3.60, 2.12)}
    kalshi.books[f"{E}-ARS"] = ([(49, 100), (50, 15)], [(48, 300)])     # ask No: 50 × 15, 51 × 100
    asyncio.run(runner.take("epl", "alineaciones"))
    ap = [a for a in notifier.sent if a.type == "APOSTAR"]
    assert len(ap) == 1 and kalshi.orderbook_calls == 1
    assert "Orden: MERCADO a 50¢ · edge neto +2.3" in ap[0].text
    assert "Stake: 0.6 % = $12.08 → 15 contratos" in ap[0].text
    assert "Compra 15 a 50¢; no subas a 51¢" in ap[0].text
    assert "poco_volumen" not in ap[0].text                              # ACL-16
    assert "No pagar más de: 51¢ con límite / 50¢ cruzando el spread" in ap[0].text

    n = len(notifier.sent)
    clock.set(kick - timedelta(minutes=62))
    book(47, 49)                                                         # No ask 53
    asyncio.run(runner.take("epl", "alineaciones"))
    assert notifier.sent[n:] == []
    cand = db.candidate(ap[0].candidate_id)
    assert cand["state"] == "vigilancia"


def test_9_3_sin_confirmar_actualiza_alerta():
    kick = datetime(2026, 12, 5, 14, 30, tzinfo=UTC)
    close = (kick + timedelta(hours=48)).isoformat().replace("+00:00", "Z")
    clock = FakeClock(kick - timedelta(hours=20))
    ev = OddsEvent("e_bvbsch", "soccer_germany_bundesliga", kick, "Borussia Dortmund", "FC Schalke 04")
    cfg, db, kalshi, odds, notifier, runner, commands = build(clock, [ev])
    set_bankroll(db, 2000, clock(), cfg.timezone_display, 0.2)
    E, T = "KXBUNDESLIGAGAME-26DEC05BVBSCH", "KXBUNDESLIGATOTAL-26DEC05BVBSCH"
    kalshi.game = [market(f"{E}-BVB", E, 60, 62, sub="Dortmund", close=close),
                   market(f"{E}-SCH", E, 16, 18, sub="Schalke", close=close),
                   market(f"{E}-TIE", E, 20, 22, sub="Tie", close=close)]
    kalshi.total = [market(f"{T}-4", T, 34, 37, floor=3.5, close=close),            # No bid 63 / ask 66
                    market(f"{T}-5", T, 12, 12, floor=4.5, close=close)]            # No ask 88
    odds.prices["e_bvbsch"] = {"totals": (2.75, 1.98, 1.92)}
    asyncio.run(runner.take("bundesliga", "dia_antes"))
    ap = [a for a in notifier.sent if a.type == "APOSTAR"]
    assert len(ap) == 1 and "Under 3.5" in ap[0].text and "LÍMITE a 64¢" in ap[0].text
    assert "Stake: 1.2 % = $23.92 → 37 contratos" in ap[0].text           # maker 0 en totales (ACL-07)
    cid = ap[0].candidate_id
    asyncio.run(commands.handle(f"/sinconfirmar {cid}"))
    ap2 = [a for a in notifier.sent if a.type == "APOSTAR"]
    assert len(ap2) == 2
    assert "Stake: 0.6 % = $11.96 → 18 contratos" in ap2[1].text and "sin_confirmar" in ap2[1].text


def test_ajuste_mayor_de_5_descarta():
    clock = FakeClock(datetime(2026, 12, 4, 18, 2, tzinfo=UTC))
    _, db, _, _, notifier, runner, commands = chelsea_setup(clock)
    asyncio.run(runner.take("epl", "dia_antes"))
    cid = [a for a in notifier.sent if a.type == "APOSTAR"][0].candidate_id
    reply = asyncio.run(commands.handle(f"/ajuste {cid} +6 rumor"))
    assert "el mercado sabe algo" in reply
    assert db.candidate(cid)["state"] == "descartado" and db.candidate(cid)["manual_final"] == 1


def test_emparejado_dudoso_no_apuesta():
    clock = FakeClock(datetime(2026, 12, 4, 18, 2, tzinfo=UTC))
    ev = OddsEvent("e_x", "soccer_epl", KICK_91, "Chelsea FC London", "Liverpool")
    cfg, db, kalshi, odds, notifier, runner, _ = build(clock, [ev])
    db.run("DELETE FROM team_alias WHERE league='epl' AND canonical_name IN ('Chelsea')")
    E = "KXEPLGAME-26DEC05CFCLFC"
    kalshi.game = [market(f"{E}-CFC", E, 10, 12, sub="Chelsea", close=CLOSE_91),
                   market(f"{E}-LFC", E, 46, 48, sub="Liverpool", close=CLOSE_91),
                   market(f"{E}-TIE", E, 21, 23, sub="Tie", close=CLOSE_91)]
    odds.prices["e_x"] = {"h2h": (3.55, 3.95, 2.05)}
    set_bankroll(db, 2000, clock(), cfg.timezone_display, 0.2)
    asyncio.run(runner.take("epl", "dia_antes"))
    types = [a.type for a in notifier.sent]
    assert "APOSTAR" not in types and types.count("REVISAR") == 1
    assert "/alias Chelsea = Chelsea FC London" in notifier.sent[0].text


def test_alias_corrige_y_evalua_al_momento():
    """ACL-34: tras /alias el partido se evalúa con la toma reciente, sin esperar a la siguiente."""
    clock = FakeClock(datetime(2026, 12, 4, 18, 2, tzinfo=UTC))
    cfg, db, kalshi, odds, notifier, runner, commands = chelsea_setup(clock)
    db.run("DELETE FROM team_alias WHERE league='epl' AND canonical_name='Chelsea'")
    odds.events_list = [OddsEvent("e_chelie", "soccer_epl", KICK_91, "Chelsea FC London", "Liverpool")]
    asyncio.run(runner.take("epl", "dia_antes"))
    assert [a.type for a in notifier.sent] == ["REVISAR"]
    clock.set(clock() + timedelta(minutes=5))
    reply = asyncio.run(commands.handle("/alias Chelsea = Chelsea FC London"))
    assert "Alias guardado" in reply
    assert [a.type for a in notifier.sent if a.type == "APOSTAR"] == ["APOSTAR"]
