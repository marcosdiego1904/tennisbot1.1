"""T9 de docs/TESTS.md: clientes con fixtures reales de Kalshi (30 nov 2026) y sintéticas de The Odds API."""
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from parlaypro.kalshi_client import (KalshiClient, dollars_to_cents, group_events, parse_market, parse_orderbook,
                                     parse_suffix, quote_with_depth)
from parlaypro.odds_client import OddsApiError, OddsClient, parse_odds

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 11, 30, 20, 0, tzinfo=timezone.utc)


def load(name):
    return json.loads((FIX / name).read_text())


async def _nosleep(_):
    return None


def test_conversion_dolares():
    assert dollars_to_cents("0.5500") == 55
    assert dollars_to_cents("0.0000") == 0
    assert dollars_to_cents(None) is None


def test_parse_mercados_reales():
    game = [parse_market(m, "KXEPLGAME", NOW) for m in load("kalshi/markets_epl_game_totars.json")["markets"]]
    total = [parse_market(m, "KXEPLTOTAL", NOW) for m in load("kalshi/markets_epl_total_totars.json")["markets"]]
    kinds = sorted(m.kind for m in total)
    assert kinds == ["over_0.5", "over_1.5", "over_2.5", "over_3.5", "over_4.5", "over_5.5"]
    assert all(not m.counts_extra_time for m in game + total)
    events, problems = group_events("epl", game, total)
    assert problems == [] and len(events) == 1
    ev = events[0]
    assert (ev.home_code, ev.away_code, ev.home_name, ev.away_name) == ("TOT", "ARS", "Tottenham", "Arsenal")
    assert ev.kickoff_utc == datetime(2026, 12, 6, 16, 30, tzinfo=timezone.utc)
    assert ev.match_date == "2026-12-06"
    assert set(ev.markets) >= {"win_home", "win_away", "draw", "over_2.5", "over_3.5", "over_4.5"}
    assert ev.home_uuid and ev.home_uuid != ev.away_uuid
    q = ev.markets["over_2.5"].quote
    assert q.no_ask is not None and q.no_ask == 100 - q.yes_bid


def test_codigos_ambiguos_ligue1():
    raw = load("kalshi/markets_ligue1_game.json")["markets"]
    game = [parse_market(m, "KXLIGUE1GAME", NOW) for m in raw]
    events, problems = group_events("ligue1", game, [])
    by_suffix = {e.suffix: e for e in events}
    assert problems == []
    lyon_om = by_suffix["26DEC13OLOLM"]
    assert (lyon_om.home_code, lyon_om.away_code) == ("OL", "OLM")
    assert (by_suffix["26DEC06ESTOL"].home_code, by_suffix["26DEC06ESTOL"].away_code) == ("EST", "OL")


def test_reglas_con_prorroga_no_comparables():
    raw = dict(load("kalshi/markets_epl_game_totars.json")["markets"][0])
    raw["rules_primary"] = "If Arsenal wins the game including extra time, then Yes."
    assert parse_market(raw, "KXEPLGAME", NOW).counts_extra_time


def test_orderbook():
    yes, no = parse_orderbook({"orderbook_fp": {"yes_dollars": [["0.53", "302"], ["0.55", "5"]],
                                                "no_dollars": [["0.40", "800"], ["0.42", "1"]]}})
    assert yes[-1].price_c == 55 and no[-1].price_c == 42
    raw = load("kalshi/markets_epl_game_totars.json")["markets"][0]
    q = quote_with_depth(parse_market(raw, "KXEPLGAME", NOW).quote, yes, no, NOW)
    sb = q.side_book("no")
    assert (sb.bid_c, sb.ask_c, sb.ask_size) == (42, 45, 5)
    assert [(l.price_c, l.qty) for l in sb.ask_levels] == [(45, 5), (47, 302)]
    parse_orderbook(load("kalshi/orderbook_epl_totars_ars.json"))


def test_suffix():
    assert parse_suffix("26DEC06TOTARS") == ("2026-12-06", "TOTARS")
    assert parse_suffix("basura") is None


def test_kalshi_client_paginacion_y_429():
    calls = {"n": 0}
    pages = load("kalshi/markets_epl_game_totars.json")

    def handler(request: httpx.Request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"x-ratelimit-reset": "0"})
        if "cursor" not in request.url.params:
            return httpx.Response(200, json={"markets": pages["markets"][:2], "cursor": "abc"})
        return httpx.Response(200, json={"markets": pages["markets"][2:], "cursor": ""})

    async def run():
        c = KalshiClient("https://k.test/trade-api/v2", transport=httpx.MockTransport(handler), sleep=_nosleep)
        out = await c.list_markets(series_ticker="KXEPLGAME")
        await c.aclose()
        return out

    assert len(asyncio.run(run())) == 3


def test_kalshi_sin_escritura():
    assert not any(n in dir(KalshiClient) for n in ("post", "place_order", "create_order", "cancel_order"))


def test_parse_odds_sintetico():
    events, snaps = parse_odds(load("oddsapi/odds_epl_sintetico.json"), NOW, 450)
    assert len(events) == 3
    by = {(s.event_id, s.market): s for s in snaps}
    h2h = by[("evt_totars", "h2h")]
    assert (h2h.price_home, h2h.price_draw, h2h.price_away) == (3.90, 3.70, 1.98)   # por nombre, no por posición
    assert by[("evt_totars", "totals")].line == 2.5
    assert not any(s.event_id == "evt_sin_pinnacle" for s in snaps)
    assert by[("evt_dos_lineas", "totals")].line == 2.75                          # línea más pareja
    assert h2h.pinnacle_last_update == datetime(2026, 12, 5, 16, 29, 41, tzinfo=timezone.utc)
    assert h2h.credits_remaining == 450


def test_odds_client_creditos_y_errores():
    def handler(request):
        assert request.url.params["bookmakers"] == "pinnacle"
        return httpx.Response(200, json=load("oddsapi/odds_epl_sintetico.json"),
                              headers={"x-requests-remaining": "39", "x-requests-used": "461"})

    async def run():
        c = OddsClient("https://o.test/v4", "k", transport=httpx.MockTransport(handler), sleep=_nosleep)
        out = await c.odds("soccer_epl")
        await c.aclose()
        return out

    _, snaps, remaining = asyncio.run(run())
    assert remaining == 39 and snaps[0].credits_remaining == 39

    async def nokey():
        c = OddsClient("https://o.test/v4", None)
        try:
            await c.events("soccer_epl")
        finally:
            await c.aclose()

    with pytest.raises(OddsApiError):
        asyncio.run(nokey())
