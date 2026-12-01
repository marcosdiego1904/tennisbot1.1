"""Tipos de dominio. Precios Kalshi en centavos (int), probabilidades 0–1 (float), horas en UTC."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

Pick = Literal["no_home", "no_away", "u25", "u35", "u45"]
PICKS: tuple[str, ...] = ("no_home", "no_away", "u25", "u35", "u45")
Route = Literal["direct_no", "draw_plus_opp"]
State = Literal["descartado", "vigilancia", "apostar", "alertado", "apostado", "caducado"]
OrderType = Literal["limite", "mercado", "ninguna"]
Side = Literal["yes", "no"]

UNDER_LINES = {"u25": 2.5, "u35": 3.5, "u45": 4.5}


@dataclass(frozen=True, slots=True)
class FeeModel:
    """Comisión por contrato = coef · P · (1 − P) (7.4). ACL-07: el coef maker depende de la serie."""
    taker: float = 0.07
    maker: float = 0.0175


@dataclass(frozen=True, slots=True)
class BookLevel:
    price_c: int
    qty: float


@dataclass(frozen=True, slots=True)
class SideBook:
    """Lo que ve quien compra un lado (Sí o No) de un mercado."""
    ticker: str
    side: Side
    bid_c: int | None          # mejor bid de este lado
    ask_c: int | None          # = 100 − mejor bid del lado contrario
    ask_size: float            # contratos disponibles al mejor ask
    ask_levels: tuple[BookLevel, ...] = ()   # ascendente por precio; vacío si solo top of book
    volume_24h: float = 0.0
    quote_id: int | None = None

    @property
    def spread_c(self) -> int | None:
        if self.bid_c is None or self.ask_c is None:
            return None
        return self.ask_c - self.bid_c


@dataclass(frozen=True, slots=True)
class KalshiQuote:
    ticker: str
    taken_at: datetime
    yes_bid: int | None
    yes_ask: int | None
    no_bid: int | None
    no_ask: int | None
    yes_bid_size: float = 0.0     # tamaño del mejor bid Sí = tamaño del ask del No
    no_bid_size: float = 0.0      # tamaño del ask del Sí (derivado del libro; 0 si no se conoce)
    yes_ask_size: float = 0.0
    volume_24h: float = 0.0
    last_price: int | None = None
    yes_bid_levels: tuple[BookLevel, ...] = ()   # solo si se pidió /orderbook
    no_bid_levels: tuple[BookLevel, ...] = ()
    id: int | None = None

    def side_book(self, side: Side) -> SideBook:
        if side == "no":
            levels = tuple(sorted((BookLevel(100 - l.price_c, l.qty) for l in self.yes_bid_levels),
                                  key=lambda l: l.price_c))
            return SideBook(self.ticker, "no", self.no_bid, self.no_ask, self.yes_bid_size, levels,
                            self.volume_24h, self.id)
        levels = tuple(sorted((BookLevel(100 - l.price_c, l.qty) for l in self.no_bid_levels),
                              key=lambda l: l.price_c))
        ask_size = self.yes_ask_size or self.no_bid_size
        return SideBook(self.ticker, "yes", self.yes_bid, self.yes_ask, ask_size, levels,
                        self.volume_24h, self.id)


@dataclass(frozen=True, slots=True)
class KalshiMarket:
    ticker: str
    event_ticker: str
    series_ticker: str
    kind: str                    # win_home | win_away | draw | over_2.5 …  (o team:<code> antes de resolver local/visitante)
    line: float | None
    team_code: str | None
    team_name: str | None
    team_uuid: str | None
    rules_text_hash: str
    counts_extra_time: bool
    close_time: datetime | None
    status: str
    quote: KalshiQuote


@dataclass(frozen=True, slots=True)
class KalshiEvent:
    """Un partido en Kalshi: su evento 1X2 y (si existe) su evento de totales, unidos por sufijo (ACL-05)."""
    league: str
    suffix: str                  # 26DEC06TOTARS
    match_date: str              # 2026-12-06 (del ticker)
    home_code: str
    away_code: str
    home_name: str
    away_name: str
    home_uuid: str | None
    away_uuid: str | None
    kickoff_utc: datetime | None   # close_time − 48 h (ACL-04)
    markets: dict[str, KalshiMarket]   # kind → mercado
    counts_extra_time: bool


@dataclass(frozen=True, slots=True)
class OddsEvent:
    id: str
    sport_key: str
    commence_time: datetime
    home_team: str
    away_team: str


@dataclass(frozen=True, slots=True)
class OddsSnapshotData:
    """Una toma de un mercado Pinnacle de un partido (sin id todavía)."""
    event_id: str
    market: str                  # h2h | totals
    taken_at: datetime
    pinnacle_last_update: datetime | None
    line: float | None = None
    price_home: float | None = None
    price_draw: float | None = None
    price_away: float | None = None
    price_over: float | None = None
    price_under: float | None = None
    credits_remaining: int | None = None


@dataclass(frozen=True, slots=True)
class FairPrice:
    p_home: float | None = None
    p_draw: float | None = None
    p_away: float | None = None
    overround_h2h: float | None = None
    overround_totals: float | None = None
    lam: float | None = None
    main_line: float | None = None
    p_u25: float | None = None
    p_u35: float | None = None
    p_u45: float | None = None
    flags: tuple[str, ...] = ()

    @property
    def p_no_home(self) -> float | None:
        return None if self.p_home is None else 1.0 - self.p_home

    @property
    def p_no_away(self) -> float | None:
        return None if self.p_away is None else 1.0 - self.p_away

    def for_pick(self, pick: str) -> float | None:
        return {
            "no_home": self.p_no_home, "no_away": self.p_no_away,
            "u25": self.p_u25, "u35": self.p_u35, "u45": self.p_u45,
        }[pick]


@dataclass(frozen=True, slots=True)
class RouteLeg:
    ticker: str
    side: Side
    label: str                   # "No en ¿Ganará Chelsea?" / "Sí empate"
    book: SideBook
    fees: FeeModel


@dataclass(frozen=True, slots=True)
class PrevContext:
    """Para la regla 7.7.3: la toma Pinnacle anterior de esta pierna."""
    p_fair: float
    ask_c: int | None


@dataclass(frozen=True, slots=True)
class RouteEval:
    route: str
    legs: tuple[RouteLeg, ...]
    ask_cost_c: float | None         # Σ (ask + fee taker) — base para elegir ruta (7.5)
    edge_taker: float | None
    edge_limit: float | None
    limit_prices_c: tuple[int, ...] | None
    spread_c: int | None             # spread de la pata (máximo si hay dos)


@dataclass(frozen=True, slots=True)
class LegEval:
    pick: str
    route: str
    p_fair: float
    adjust_pts: float
    p_final: float
    exec_price_c: int | None         # ask (taker) o límite según la orden; suma de patas en ruta B
    spread_c: int | None
    fee_taker_c: float | None        # por contrato, al ask
    fee_maker_c: float | None        # por contrato, al precio límite
    edge_taker: float | None
    edge_limit: float | None
    best_edge: float | None
    order_type: str                  # limite | mercado | ninguna
    limit_price_c: int | None
    max_price_taker_c: int | None
    max_price_limit_c: int | None
    cost_c: float | None             # precio + comisión por contrato de la orden recomendada (c de 7.8)
    contracts_available: float | None   # para orden a mercado: contratos a precio ≤ no pagar más de
    flags: tuple[str, ...]
    chosen: RouteEval | None = None
    alternative: RouteEval | None = None
    reason: str = ""


@dataclass(frozen=True, slots=True)
class Stake:
    pct: float
    usd: float
    contracts: int
    reasons: tuple[str, ...] = ()
    blockers: tuple[str, ...] = ()


@dataclass(slots=True)
class Alert:
    type: str                        # APOSTAR | VIGILAR | REVISAR | RECORDATORIO | PAUSA | REVISION | ...
    text: str
    key: str                         # base del hash de dedupe
    candidate_id: int | None = None
    extra: dict = field(default_factory=dict)
