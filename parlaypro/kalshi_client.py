"""Kalshi Trade API v2 — solo lectura (RF-02, RF-05; ACL-01..10, docs/APIS.md §1).

Las lecturas son públicas. Si hay KALSHI_API_KEY/KALSHI_API_SECRET (las mismas del antiguo bot de tenis) se firman
igual que allí (RSA-PSS SHA256); si la firma es rechazada se reintenta sin firmar. Este módulo NO tiene ningún
método de escritura: colocar órdenes es la fase 3 (RF-23).
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import re
import time
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Awaitable, Callable, Iterable

import httpx

from parlaypro.models import BookLevel, KalshiEvent, KalshiMarket, KalshiQuote
from parlaypro.timeutil import parse_iso, utcnow

log = logging.getLogger(__name__)

NINETY_MIN_RE = re.compile(r"does not include extra time or penalties", re.IGNORECASE)
TEAMS_RE = re.compile(r"\bthe (.+?) vs\.? (.+?) professional", re.IGNORECASE)
SUFFIX_RE = re.compile(r"^(\d{2})([A-Z]{3})(\d{2})([A-Z0-9]+)$")
_MONTHS = {m: i + 1 for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"])}


class KalshiError(Exception):
    pass


# --- Conversión (ACL-02) -------------------------------------------------------------------------

def dollars_to_cents(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int((Decimal(str(value)) * 100).quantize(Decimal(1)))
    except InvalidOperation as exc:
        raise KalshiError(f"precio no válido: {value!r}") from exc


def to_float(value: Any) -> float:
    if value is None or value == "":
        return 0.0
    return float(Decimal(str(value)))


def _bid(c: int | None) -> int | None:
    return c if c is not None and 0 < c < 100 else None


def _ask(c: int | None) -> int | None:
    return c if c is not None and 0 < c < 100 else None


def rules_hash(primary: str, secondary: str) -> str:
    norm = " ".join(f"{primary} {secondary}".split()).lower()
    return hashlib.sha256(norm.encode()).hexdigest()


def parse_quote(raw: dict, taken_at: datetime) -> KalshiQuote:
    """Top of book desde un mercado de /markets. Campos *_dollars y *_fp (ACL-02)."""
    for required in ("yes_bid_dollars", "yes_ask_dollars", "no_bid_dollars", "no_ask_dollars"):
        if required not in raw:
            raise KalshiError(f"falta {required} en {raw.get('ticker')}: ¿cambió la API?")
    return KalshiQuote(
        ticker=raw["ticker"], taken_at=taken_at,
        yes_bid=_bid(dollars_to_cents(raw["yes_bid_dollars"])),
        yes_ask=_ask(dollars_to_cents(raw["yes_ask_dollars"])),
        no_bid=_bid(dollars_to_cents(raw["no_bid_dollars"])),
        no_ask=_ask(dollars_to_cents(raw["no_ask_dollars"])),
        yes_bid_size=to_float(raw.get("yes_bid_size_fp")),
        yes_ask_size=to_float(raw.get("yes_ask_size_fp")),
        volume_24h=to_float(raw.get("volume_24h_fp")),
        last_price=dollars_to_cents(raw.get("last_price_dollars")),
    )


def parse_orderbook(raw: dict) -> tuple[tuple[BookLevel, ...], tuple[BookLevel, ...]]:
    """(bids Sí, bids No) ascendentes (ACL-03)."""
    ob = raw.get("orderbook_fp")
    if ob is None:
        raise KalshiError("respuesta de orderbook sin 'orderbook_fp'")

    def levels(key: str) -> tuple[BookLevel, ...]:
        out = [BookLevel(dollars_to_cents(p), to_float(q)) for p, q in (ob.get(key) or [])]
        return tuple(sorted((l for l in out if l.qty > 0), key=lambda l: l.price_c))

    return levels("yes_dollars"), levels("no_dollars")


def quote_with_depth(q: KalshiQuote, yes_levels, no_levels, taken_at: datetime) -> KalshiQuote:
    yes_bid = yes_levels[-1].price_c if yes_levels else None
    no_bid = no_levels[-1].price_c if no_levels else None
    return KalshiQuote(
        ticker=q.ticker, taken_at=taken_at, yes_bid=_bid(yes_bid), no_bid=_bid(no_bid),
        yes_ask=_ask(None if no_bid is None else 100 - no_bid), no_ask=_ask(None if yes_bid is None else 100 - yes_bid),
        yes_bid_size=yes_levels[-1].qty if yes_levels else 0.0,
        no_bid_size=no_levels[-1].qty if no_levels else 0.0,
        yes_ask_size=no_levels[-1].qty if no_levels else 0.0,
        volume_24h=q.volume_24h, last_price=q.last_price,
        yes_bid_levels=tuple(yes_levels), no_bid_levels=tuple(no_levels),
    )


def parse_market(raw: dict, series_ticker: str, taken_at: datetime) -> KalshiMarket:
    ticker = raw["ticker"]
    code = ticker.rsplit("-", 1)[1]
    primary, secondary = raw.get("rules_primary") or "", raw.get("rules_secondary") or ""
    line = raw.get("floor_strike")
    if raw.get("strike_type") == "greater" and line is not None:          # ACL-09
        kind, line, team_code = f"over_{float(line)}", float(line), None
    elif code == "TIE":
        kind, line, team_code = "draw", None, None
    else:
        kind, line, team_code = f"team:{code}", None, code
    uuid = (raw.get("custom_strike") or {}).get("soccer_team") if isinstance(raw.get("custom_strike"), dict) else None
    return KalshiMarket(
        ticker=ticker, event_ticker=raw["event_ticker"], series_ticker=series_ticker, kind=kind, line=line,
        team_code=team_code, team_name=raw.get("yes_sub_title") if team_code else None, team_uuid=uuid,
        rules_text_hash=rules_hash(primary, secondary),
        counts_extra_time=not bool(NINETY_MIN_RE.search(primary)),        # ACL-08
        close_time=parse_iso(raw.get("close_time")), status=raw.get("status", ""),
        quote=parse_quote(raw, taken_at),
    )


def event_suffix(event_ticker: str) -> str:
    return event_ticker.split("-", 1)[1]


def parse_suffix(suffix: str) -> tuple[str, str] | None:
    """'26DEC06TOTARS' → ('2026-12-06', 'TOTARS')."""
    m = SUFFIX_RE.match(suffix)
    if not m or m.group(2) not in _MONTHS:
        return None
    yy, mon, dd, teams = m.groups()
    return f"20{yy}-{_MONTHS[mon]:02d}-{dd}", teams


def group_events(league: str, game_markets: Iterable[KalshiMarket], total_markets: Iterable[KalshiMarket],
                 kickoff_offset_h: float = 48) -> tuple[list[KalshiEvent], list[str]]:
    """Une 1X2 y totales por sufijo y resuelve local/visitante con los códigos del ticker (ACL-04..06)."""
    games: dict[str, list[KalshiMarket]] = {}
    for m in game_markets:
        games.setdefault(event_suffix(m.event_ticker), []).append(m)
    totals: dict[str, list[KalshiMarket]] = {}
    for m in total_markets:
        totals.setdefault(event_suffix(m.event_ticker), []).append(m)
    events, problems = [], []
    for suffix, mkts in games.items():
        parsed = parse_suffix(suffix)
        teams = [m for m in mkts if m.team_code]
        draw = [m for m in mkts if m.kind == "draw"]
        if not parsed or len(teams) != 2 or len(draw) != 1:
            problems.append(f"{league}:{suffix}: evento 1X2 incompleto")
            continue
        match_date, team_part = parsed
        a, b = teams
        if team_part == a.team_code + b.team_code:
            home, away = a, b
        elif team_part == b.team_code + a.team_code:
            home, away = b, a
        else:
            problems.append(f"{league}:{suffix}: no se pudo determinar local/visitante")
            continue
        close = next((m.close_time for m in mkts if m.close_time), None)
        kickoff = close - timedelta(hours=kickoff_offset_h) if close else None
        markets: dict[str, KalshiMarket] = {
            "win_home": _with_kind(home, "win_home"), "win_away": _with_kind(away, "win_away"), "draw": draw[0]}
        for t in totals.get(suffix, []):
            markets[t.kind] = t
        events.append(KalshiEvent(
            league=league, suffix=suffix, match_date=match_date, home_code=home.team_code,
            away_code=away.team_code, home_name=home.team_name or home.team_code,
            away_name=away.team_name or away.team_code, home_uuid=home.team_uuid, away_uuid=away.team_uuid,
            kickoff_utc=kickoff, markets=markets,
            counts_extra_time=any(m.counts_extra_time for m in markets.values()),
        ))
    return events, problems


def _with_kind(m: KalshiMarket, kind: str) -> KalshiMarket:
    from dataclasses import replace
    return replace(m, kind=kind)


# --- Firma (copiada de legacy/tennisbot/app/kalshi_client.py) ------------------------------------

def _load_private_key(secret: str):
    from cryptography.hazmat.primitives import serialization
    return serialization.load_pem_private_key(secret.replace("\\n", "\n").encode("utf-8"), password=None)


def _sign(private_key, method: str, path: str, timestamp: str) -> str:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    message = f"{timestamp}{method}{path.split('?')[0]}".encode("utf-8")
    signature = private_key.sign(
        message, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
        hashes.SHA256())
    return base64.b64encode(signature).decode("utf-8")


# --- Cliente HTTP --------------------------------------------------------------------------------

class KalshiClient:
    def __init__(self, base_url: str, *, api_key: str | None = None, api_secret: str | None = None,
                 timeout: float = 15, retries: int = 3, transport: httpx.AsyncBaseTransport | None = None,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep, clock: Callable[[], datetime] = utcnow):
        self.base_url = base_url.rstrip("/")
        self._path_prefix = httpx.URL(self.base_url).path.rstrip("/")
        self.api_key = api_key or None
        self._private_key = None
        if api_key and api_secret:
            try:
                self._private_key = _load_private_key(api_secret)
            except Exception as exc:  # clave mal formada: se sigue sin firmar
                log.warning("KALSHI_API_SECRET no válida (%s); lecturas sin firmar", type(exc).__name__)
        self._sign_ok = self._private_key is not None
        self.retries = retries
        self._sleep = sleep
        self._clock = clock
        self._client = httpx.AsyncClient(timeout=timeout, transport=transport)
        self._fee_cache: dict[str, tuple[float, dict]] = {}

    async def aclose(self) -> None:
        await self._client.aclose()

    def _headers(self, path: str) -> dict[str, str]:
        if not self._sign_ok:
            return {}
        ts = str(int(time.time() * 1000))
        full = f"{self._path_prefix}{path}"
        return {"KALSHI-ACCESS-KEY": self.api_key, "KALSHI-ACCESS-SIGNATURE": _sign(self._private_key, "GET", full, ts),
                "KALSHI-ACCESS-TIMESTAMP": ts}

    async def get(self, path: str, params: dict | None = None) -> dict:
        last_exc: Exception | None = None
        for attempt in range(self.retries):
            try:
                resp = await self._client.get(f"{self.base_url}{path}", params=params, headers=self._headers(path))
            except httpx.TransportError as exc:
                last_exc = exc
                await self._sleep(2 ** attempt)
                continue
            if resp.status_code == 401 and self._sign_ok:
                log.warning("Kalshi rechazó la firma; se sigue con lecturas públicas sin firmar")
                self._sign_ok = False
                continue
            if resp.status_code == 429 or resp.status_code >= 500:
                last_exc = KalshiError(f"HTTP {resp.status_code} en {path}")
                wait = float(resp.headers.get("x-ratelimit-reset") or 2 ** attempt)
                await self._sleep(min(wait, 30))
                continue
            if resp.status_code >= 400:
                raise KalshiError(f"HTTP {resp.status_code} en {path}: {resp.text[:200]}")
            await self._respect_rate_limit(resp)
            return resp.json()
        raise KalshiError(f"Kalshi falló tras {self.retries} intentos en {path}: {last_exc}")

    async def _respect_rate_limit(self, resp: httpx.Response) -> None:       # ACL-10
        remaining, cost = resp.headers.get("x-ratelimit-remaining"), resp.headers.get("x-ratelimit-cost")
        if remaining is not None and cost is not None:
            try:
                if float(remaining) < float(cost):
                    await self._sleep(min(float(resp.headers.get("x-ratelimit-reset") or 1), 30))
            except ValueError:
                pass

    async def list_markets(self, *, series_ticker: str | None = None, event_ticker: str | None = None,
                           status: str | None = "open", max_pages: int = 10) -> list[dict]:
        params: dict[str, Any] = {"limit": 200}
        if series_ticker:
            params["series_ticker"] = series_ticker
        if event_ticker:
            params["event_ticker"] = event_ticker
        if status:
            params["status"] = status
        out: list[dict] = []
        cursor = None
        for _ in range(max_pages):
            p = dict(params, **({"cursor": cursor} if cursor else {}))
            data = await self.get("/markets", p)
            items = data.get("markets") or []
            out.extend(items)
            cursor = data.get("cursor")
            if not cursor or not items:
                break
        return out

    async def orderbook(self, ticker: str, depth: int | None = None):
        data = await self.get(f"/markets/{ticker}/orderbook", {"depth": depth} if depth else None)
        return parse_orderbook(data)

    async def series_fee(self, series_ticker: str, cache_hours: float = 24) -> tuple[str | None, float | None]:
        """(fee_type, fee_multiplier) de la serie (ACL-07), cacheado."""
        now = time.monotonic()
        hit = self._fee_cache.get(series_ticker)
        if hit and now - hit[0] < cache_hours * 3600:
            s = hit[1]
        else:
            s = (await self.get(f"/series/{series_ticker}")).get("series") or {}
            self._fee_cache[series_ticker] = (now, s)
        return s.get("fee_type"), s.get("fee_multiplier")

    async def league_events(self, league: str, game_series: str, total_series: str,
                            kickoff_offset_h: float = 48) -> tuple[list[KalshiEvent], list[str]]:
        taken = self._clock()
        games = [parse_market(r, game_series, taken) for r in await self.list_markets(series_ticker=game_series)]
        totals = [parse_market(r, total_series, taken) for r in await self.list_markets(series_ticker=total_series)]
        return group_events(league, games, totals, kickoff_offset_h)

    async def event_quotes(self, game_series: str, total_series: str, suffix: str) -> list[KalshiMarket]:
        taken = self._clock()
        out = []
        for series in (game_series, total_series):
            for r in await self.list_markets(event_ticker=f"{series}-{suffix}", status=None):
                out.append(parse_market(r, series, taken))
        return out
