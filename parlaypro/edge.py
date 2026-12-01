"""Comisión, rutas, edge neto, orden recomendada y "no pagar más de" (spec 7.3–7.7; ACL-14, ACL-15). Puro."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

from parlaypro.models import BookLevel, FeeModel, LegEval, PrevContext, RouteEval, RouteLeg

EPS = 1e-9


# --- 7.4 Comisión ---------------------------------------------------------------------------------

def fee_c(price_c: float, coef: float) -> float:
    """Comisión por contrato en centavos: 100 · coef · P · (1 − P)."""
    p = price_c / 100.0
    return 100.0 * coef * p * (1.0 - p)


def order_fee_usd(contracts: float, price_c: float, coef: float) -> float:
    """Comisión de una orden: ceil al centavo (7.4). Redondeo a 9 decimales antes del ceil (TESTS T3)."""
    raw_cents = contracts * fee_c(price_c, coef)
    return math.ceil(round(raw_cents, 9)) / 100.0


def fee_model_for(fee_type: str | None, multiplier: float | None, fees_cfg) -> FeeModel | None:
    """fee_type de la serie Kalshi → FeeModel (ACL-07). Tipo desconocido → None (la pierna no existe)."""
    if not fee_type or fee_type not in fees_cfg:
        return None
    entry = getattr(fees_cfg, fee_type)
    mult = 1.0 if multiplier is None else float(multiplier)
    return FeeModel(taker=entry.taker * mult, maker=entry.maker * mult)


# --- 7.5 Edge ------------------------------------------------------------------------------------

def edge_pts(p_final: float, price_c: float, fee_cents: float) -> float:
    """edge = p_final − (P + fee(P)), en puntos."""
    return 100.0 * p_final - (price_c + fee_cents)


def max_price(p_final: float, coef: float, min_edge: float) -> int | None:
    """Mayor precio entero (1–99¢) con edge ≥ min_edge (7.7.5). El coste es creciente en P."""
    best = None
    for price in range(1, 100):
        if edge_pts(p_final, price, fee_c(price, coef)) >= min_edge - EPS:
            best = price
        else:
            break
    return best


# --- 7.3 Precio ejecutable -----------------------------------------------------------------------

def walk_book(levels: Sequence[BookLevel], contracts: float) -> float | None:
    """Ask medio ponderado recorriendo niveles (ascendentes) hasta cubrir `contracts`. None si no alcanza."""
    if contracts <= 0:
        return None
    remaining, cost = contracts, 0.0
    for lvl in sorted(levels, key=lambda l: l.price_c):
        take = min(remaining, lvl.qty)
        cost += take * lvl.price_c
        remaining -= take
        if remaining <= EPS:
            return cost / contracts
    return None


def contracts_available_at(levels: Sequence[BookLevel], max_price_c: int | None,
                           top_ask_c: int | None, top_size: float) -> float:
    """Contratos comprables a precio ≤ max_price_c. Sin profundidad, solo el mejor ask."""
    if max_price_c is None:
        return 0.0
    if levels:
        return sum(l.qty for l in levels if l.price_c <= max_price_c)
    if top_ask_c is not None and top_ask_c <= max_price_c:
        return top_size
    return 0.0


# --- Rutas ---------------------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EdgeParams:
    min_edge_pts: float = 2.0
    suspicious_edge_pts: float = 10.0
    limit_offset_c: int = 1
    min_spread_for_limit_c: int = 2
    lineup_move_min_pts: float = 2.0
    lineup_kalshi_static_max_c: int = 1
    expensive_book_sum_c: int = 105
    cutoff_min: float = 10.0

    @classmethod
    def from_config(cls, cfg) -> "EdgeParams":
        e = cfg.edge
        return cls(e.min_edge_pts, e.suspicious_edge_pts, e.limit_offset_c, e.min_spread_for_limit_c,
                   e.lineup_move_min_pts, e.lineup_kalshi_static_max_c, e.expensive_book_sum_c, e.cutoff_min)


def evaluate_route(route: str, legs: Sequence[RouteLeg], p_final: float, prm: EdgeParams) -> RouteEval | None:
    """Coste al ask (taker) y coste "límite" (bid+1 con maker en las patas con spread ≥ 2; ask+taker en las demás)."""
    if not legs or any(l.book.ask_c is None for l in legs):
        return None
    ask_cost = sum(l.book.ask_c + fee_c(l.book.ask_c, l.fees.taker) for l in legs)
    edge_taker = 100.0 * p_final - ask_cost
    spreads = [l.book.spread_c for l in legs]
    limit_prices: list[int] = []
    limit_cost = 0.0
    any_limit = False
    for leg, spread in zip(legs, spreads):
        if spread is not None and spread >= prm.min_spread_for_limit_c:
            price = leg.book.bid_c + prm.limit_offset_c
            limit_cost += price + fee_c(price, leg.fees.maker)
            any_limit = True
        else:
            price = leg.book.ask_c
            limit_cost += price + fee_c(price, leg.fees.taker)
        limit_prices.append(price)
    edge_limit = (100.0 * p_final - limit_cost) if any_limit else None
    known = [s for s in spreads if s is not None]
    spread = max(known) if known else None
    return RouteEval(route, tuple(legs), ask_cost, edge_taker, edge_limit,
                     tuple(limit_prices) if any_limit else None, spread)


def evaluate_leg(
    pick: str,
    p_fair: float,
    adjust_pts: float,
    routes: dict[str, Sequence[RouteLeg]],
    prm: EdgeParams,
    *,
    minutes_to_kickoff: float,
    in_lineup_window: bool = False,
    prev: PrevContext | None = None,
    yes_ask_sum_1x2: int | None = None,
    base_flags: Sequence[str] = (),
) -> LegEval | None:
    """Evalúa una pierna con todas sus rutas y devuelve la recomendación (ACL-14). None si no hay precio ejecutable."""
    p_final = min(1.0, max(0.0, p_fair + adjust_pts / 100.0))
    evals = [r for r in (evaluate_route(name, legs, p_final, prm) for name, legs in routes.items()) if r]
    if not evals:
        return None
    evals.sort(key=lambda r: (r.ask_cost_c, 0 if r.route == "direct_no" else 1))   # 7.5: ruta de menor coste
    chosen = evals[0]
    alternative = evals[1] if len(evals) > 1 else None
    flags = list(base_flags)

    if pick in ("no_home", "no_away") and yes_ask_sum_1x2 is not None and yes_ask_sum_1x2 > prm.expensive_book_sum_c:
        flags.append("libro_caro")

    single = len(chosen.legs) == 1
    leg0 = chosen.legs[0]
    ask_now = sum(l.book.ask_c for l in chosen.legs)

    moved = False
    if in_lineup_window and prev is not None and prev.ask_c is not None:
        pin_move = abs(p_fair - prev.p_fair) * 100.0
        kal_move = abs(ask_now - prev.ask_c)
        moved = pin_move >= prm.lineup_move_min_pts - EPS and kal_move < prm.lineup_kalshi_static_max_c

    all_tight = all((l.book.spread_c is not None and l.book.spread_c < prm.min_spread_for_limit_c) for l in chosen.legs)
    min_e = prm.min_edge_pts - EPS
    et, el = chosen.edge_taker, chosen.edge_limit
    candidates = [e for e in (et, el) if e is not None]
    best = max(candidates) if candidates else None

    if minutes_to_kickoff < prm.cutoff_min:
        flags.append("menos_10_min")
        order = "ninguna"
    elif "libro_caro" in flags:
        order = "limite" if (el is not None and el >= min_e) else "ninguna"
    elif moved and et >= min_e:
        order = "mercado"
    elif all_tight and et >= min_e:
        order = "mercado"
    elif el is not None and el >= min_e:
        order = "limite"
    elif et >= min_e and el is None:
        order = "mercado"      # spread desconocido en alguna pata pero el ask tiene edge
    else:
        order = "ninguna"

    if best is not None and best > prm.suspicious_edge_pts:
        flags.append("edge_sospechoso")

    # Precio de la orden y coste c por contrato (7.8)
    limit_price = exec_price = None
    cost = fee_t = fee_m = None
    fee_t = sum(fee_c(l.book.ask_c, l.fees.taker) for l in chosen.legs)
    if order == "mercado":
        exec_price = ask_now
        cost = chosen.ask_cost_c
    elif order == "limite":
        limit_price = sum(chosen.limit_prices_c)
        exec_price = limit_price
        cost = 100.0 * p_final - el
        fee_m = cost - limit_price

    # "No pagar más de" (7.7.5): solo con una pata; en ruta B se informa por pata en la alerta.
    max_t = max_l = None
    available = None
    if single:
        max_t = max_price(p_final, leg0.fees.taker, prm.min_edge_pts)
        max_l = max_price(p_final, leg0.fees.maker, prm.min_edge_pts)
        if order == "mercado":
            available = contracts_available_at(leg0.book.ask_levels, max_t, leg0.book.ask_c, leg0.book.ask_size)
    elif order == "mercado":
        available = min(l.book.ask_size for l in chosen.legs)

    return LegEval(
        pick=pick, route=chosen.route, p_fair=p_fair, adjust_pts=adjust_pts, p_final=p_final,
        exec_price_c=exec_price, spread_c=chosen.spread_c, fee_taker_c=fee_t, fee_maker_c=fee_m,
        edge_taker=et, edge_limit=el, best_edge=best, order_type=order, limit_price_c=limit_price,
        max_price_taker_c=max_t, max_price_limit_c=max_l, cost_c=cost, contracts_available=available,
        flags=tuple(dict.fromkeys(flags)), chosen=chosen, alternative=alternative,
        reason="pinnacle_se_movio" if (moved and order == "mercado") else "",
    )


def apply_adjustment(pts: float, reason: str | None, max_adjust: float) -> tuple[bool, str]:
    """Valida un ajuste manual (7.6). Devuelve (aceptado, motivo_si_no)."""
    if not reason or not reason.strip():
        return False, "falta el motivo"
    if abs(pts) > max_adjust + EPS:
        return False, "el mercado sabe algo"
    return True, ""
