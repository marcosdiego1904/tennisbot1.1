"""The Odds API v4 — calendario (gratis) y cuotas Pinnacle (RF-01, RF-04; RNF-02, RNF-05; docs/APIS.md §2).

Las llamadas a /odds gastan créditos: solo las hace el scheduler, previa autorización de budget.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Awaitable, Callable

import httpx

from parlaypro.models import OddsEvent, OddsSnapshotData
from parlaypro.timeutil import parse_iso, utcnow

log = logging.getLogger(__name__)


class OddsApiError(Exception):
    pass


def parse_events(data: list[dict]) -> list[OddsEvent]:
    return [OddsEvent(e["id"], e["sport_key"], parse_iso(e["commence_time"]), e["home_team"], e["away_team"])
            for e in data]


def _pick_main_total(outcomes: list[dict]) -> tuple[float, float, float] | None:
    """Agrupa Over/Under por 'point'. Si hay varias líneas, la principal es la de cuotas más parejas."""
    by_point: dict[float, dict[str, float]] = {}
    for o in outcomes:
        if o.get("point") is None or o.get("price") is None:
            continue
        by_point.setdefault(float(o["point"]), {})[o["name"].lower()] = float(o["price"])
    lines = [(pt, d["over"], d["under"]) for pt, d in by_point.items() if "over" in d and "under" in d]
    if not lines:
        return None
    return min(lines, key=lambda t: abs(t[1] - t[2]))


def parse_odds(data: list[dict], taken_at: datetime, credits_remaining: int | None,
               bookmaker: str = "pinnacle") -> tuple[list[OddsEvent], list[OddsSnapshotData]]:
    """Convierte /odds en eventos + tomas por mercado. Sin Pinnacle → sin toma (principio 3)."""
    events, snaps = parse_events(data), []
    for e in data:
        bm = next((b for b in e.get("bookmakers") or [] if b.get("key") == bookmaker), None)
        if bm is None:
            continue
        for m in bm.get("markets") or []:
            last = parse_iso(m.get("last_update") or bm.get("last_update"))
            outcomes = m.get("outcomes") or []
            if m.get("key") == "h2h":
                prices = {o["name"]: float(o["price"]) for o in outcomes}
                home, away, draw = prices.get(e["home_team"]), prices.get(e["away_team"]), prices.get("Draw")
                if None in (home, away, draw):
                    log.warning("h2h incompleto en %s", e["id"])
                    continue
                snaps.append(OddsSnapshotData(e["id"], "h2h", taken_at, last, price_home=home, price_draw=draw,
                                              price_away=away, credits_remaining=credits_remaining))
            elif m.get("key") == "totals":
                main = _pick_main_total(outcomes)
                if main is None:
                    continue
                line, over, under = main
                snaps.append(OddsSnapshotData(e["id"], "totals", taken_at, last, line=line, price_over=over,
                                              price_under=under, credits_remaining=credits_remaining))
    return events, snaps


class OddsClient:
    def __init__(self, base_url: str, api_key: str | None, *, regions: str = "eu", bookmaker: str = "pinnacle",
                 timeout: float = 20, retries: int = 3, transport: httpx.AsyncBaseTransport | None = None,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep, clock: Callable[[], datetime] = utcnow):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.regions, self.bookmaker = regions, bookmaker
        self.retries = retries
        self._sleep, self._clock = sleep, clock
        self._client = httpx.AsyncClient(timeout=timeout, transport=transport)
        self.last_credits_remaining: int | None = None

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str, params: dict) -> tuple[list[dict], httpx.Headers]:
        if not self.api_key:
            raise OddsApiError("falta ODDS_API_KEY")
        last_exc: Exception | None = None
        for attempt in range(self.retries):
            try:
                resp = await self._client.get(f"{self.base_url}{path}", params={"apiKey": self.api_key, **params})
            except httpx.TransportError as exc:
                last_exc = exc
                await self._sleep(2 ** attempt)
                continue
            self._read_credits(resp.headers)
            if resp.status_code == 429 or resp.status_code >= 500:
                last_exc = OddsApiError(f"HTTP {resp.status_code}")
                await self._sleep(2 ** attempt)
                continue
            if resp.status_code >= 400:
                raise OddsApiError(self._scrub(f"HTTP {resp.status_code} en {path}: {resp.text[:200]}"))
            return resp.json(), resp.headers
        raise OddsApiError(self._scrub(f"The Odds API falló tras {self.retries} intentos: {last_exc}"))

    def _scrub(self, msg: str) -> str:
        """Nunca dejar la clave en un mensaje de error, log o alerta (RNF-08)."""
        return msg.replace(self.api_key, "***") if self.api_key else msg

    def _read_credits(self, headers: httpx.Headers) -> None:
        rem = headers.get("x-requests-remaining")
        if rem is not None:
            try:
                self.last_credits_remaining = int(float(rem))
            except ValueError:
                pass

    async def events(self, sport_key: str) -> list[OddsEvent]:
        """GET /sports/{sport}/events — 0 créditos."""
        data, _ = await self._get(f"/sports/{sport_key}/events", {})
        return parse_events(data)

    async def odds(self, sport_key: str, markets: tuple[str, ...] = ("h2h", "totals"),
                   event_ids: list[str] | None = None) -> tuple[list[OddsEvent], list[OddsSnapshotData], int | None]:
        """GET /sports/{sport}/odds — cuesta len(markets) créditos por región."""
        params = {"regions": self.regions, "markets": ",".join(markets), "bookmakers": self.bookmaker,
                  "oddsFormat": "decimal", "dateFormat": "iso"}
        if event_ids:
            params["eventIds"] = ",".join(event_ids)
        taken = self._clock()
        data, _ = await self._get(f"/sports/{sport_key}/odds", params)
        events, snaps = parse_odds(data, taken, self.last_credits_remaining, self.bookmaker)
        return events, snaps, self.last_credits_remaining
