"""Clientes falsos y reloj controlable para las simulaciones de punta a punta (T10)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from parlaypro.kalshi_client import group_events, parse_market
from parlaypro.models import BookLevel, OddsEvent, OddsSnapshotData

UTC = timezone.utc


class FakeClock:
    def __init__(self, now: datetime):
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def set(self, now: datetime):
        self.now = now


def market(ticker, event, yes_bid, yes_ask, *, sub="", floor=None, close=None, vol=1000.0, yes_bid_size=500.0,
           uuid=None):
    """Mercado Kalshi en el formato real de la API (*_dollars, *_fp)."""
    d = lambda c: "0.0000" if c is None else f"{c / 100:.4f}"
    raw = {
        "ticker": ticker, "event_ticker": event, "yes_sub_title": sub, "status": "active",
        "yes_bid_dollars": d(yes_bid), "yes_ask_dollars": d(yes_ask),
        "no_bid_dollars": d(None if yes_ask is None else 100 - yes_ask),
        "no_ask_dollars": d(None if yes_bid is None else 100 - yes_bid),
        "yes_bid_size_fp": f"{yes_bid_size:.2f}", "yes_ask_size_fp": "500.00", "volume_24h_fp": f"{vol:.2f}",
        "last_price_dollars": d(yes_bid), "close_time": close,
        "rules_primary": "If X wins the A vs B professional EPL soccer game after 90 minutes plus stoppage time "
                         "(does not include extra time or penalties), then the market resolves to Yes.",
        "rules_secondary": "",
    }
    if floor is not None:
        raw.update(strike_type="greater", floor_strike=floor)
    elif uuid:
        raw["custom_strike"] = {"soccer_team": uuid}
    return raw


class FakeKalshi:
    def __init__(self, clock):
        self.clock = clock
        self.game: list[dict] = []
        self.total: list[dict] = []
        self.books: dict[str, tuple[list, list]] = {}
        self.fee = {"KXEPLGAME": ("quadratic_with_maker_fees", 1), "KXEPLTOTAL": ("quadratic", 1),
                    "KXBUNDESLIGAGAME": ("quadratic_with_maker_fees", 1), "KXBUNDESLIGATOTAL": ("quadratic", 1)}
        self.orderbook_calls = 0

    def _series(self, league):
        return {"epl": ("KXEPLGAME", "KXEPLTOTAL"), "bundesliga": ("KXBUNDESLIGAGAME", "KXBUNDESLIGATOTAL")}.get(league)

    async def league_events(self, league, game_series, total_series, kickoff_offset_h=48):
        now = self.clock()
        g = [parse_market(r, game_series, now) for r in self.game if r["event_ticker"].startswith(game_series + "-")]
        t = [parse_market(r, total_series, now) for r in self.total if r["event_ticker"].startswith(total_series + "-")]
        return group_events(league, g, t, kickoff_offset_h)

    async def series_fee(self, series, cache_hours=24):
        return self.fee.get(series, ("quadratic_with_maker_fees", 1))

    async def event_quotes(self, game_series, total_series, suffix):
        now = self.clock()
        out = []
        for series, rows in ((game_series, self.game), (total_series, self.total)):
            out += [parse_market(r, series, now) for r in rows if r["event_ticker"] == f"{series}-{suffix}"]
        return out

    async def orderbook(self, ticker, depth=None):
        self.orderbook_calls += 1
        yes, no = self.books[ticker]
        return tuple(BookLevel(p, q) for p, q in yes), tuple(BookLevel(p, q) for p, q in no)

    async def aclose(self):
        pass


class FakeOdds:
    def __init__(self, clock, events: list[OddsEvent]):
        self.clock = clock
        self.events_list = events
        self.prices: dict[str, dict] = {}       # event_id → {"h2h": (h, d, a), "totals": (line, o, u)}
        self.last_update_lag = timedelta(minutes=1)
        self.remaining = 400
        self.odds_calls = 0
        self.api_key = "fake"

    @property
    def configured(self):
        return True

    async def events(self, sport_key):
        return [e for e in self.events_list if e.sport_key == sport_key]

    async def odds(self, sport_key, markets=("h2h", "totals"), event_ids=None):
        self.odds_calls += 1
        self.remaining -= 2
        now = self.clock()
        last = now - self.last_update_lag
        snaps = []
        for e in await self.events(sport_key):
            p = self.prices.get(e.id, {})
            if "h2h" in p:
                h, d, a = p["h2h"]
                snaps.append(OddsSnapshotData(e.id, "h2h", now, last, price_home=h, price_draw=d, price_away=a,
                                              credits_remaining=self.remaining))
            if "totals" in p:
                line, o, u = p["totals"]
                snaps.append(OddsSnapshotData(e.id, "totals", now, last, line=line, price_over=o, price_under=u,
                                              credits_remaining=self.remaining))
        return await self.events(sport_key), snaps, self.remaining

    async def aclose(self):
        pass
