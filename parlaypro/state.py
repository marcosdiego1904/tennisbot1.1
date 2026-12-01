"""Máquina de estados de una pierna (spec 8.2; ACL-24). Pura."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

EPS = 1e-9

# Motivos que convierten una APOSTAR en REVISAR (dato dudoso)
REVIEW_BLOCKERS = {"match_dudoso", "stale", "overround_alto", "edge_sospechoso", "counts_extra_time",
                   "fee_desconocido", "lambda_sin_solucion"}
# Motivos que convierten una APOSTAR en VIGILAR (riesgo / bankroll)
STAKE_BLOCKERS = {"pausa", "sin_bankroll", "tope_diario", "tope_partido", "max_piernas", "stake_minimo",
                  "scanner_parado"}

FINAL_STATES = {"apostado", "caducado"}


@dataclass(frozen=True, slots=True)
class Transition:
    state: str
    alert: str | None            # APOSTAR | VIGILAR | REVISAR | None
    reasons: tuple[str, ...] = ()


def transition(
    current: str | None,
    *,
    manual_final: bool,
    best_edge: float | None,
    order_type: str,
    blockers: Iterable[str],
    minutes_to_kickoff: float,
    min_edge: float = 2.0,
    watch_floor: float = -1.0,
    cutoff_min: float = 10.0,
) -> Transition:
    blockers = set(blockers)
    if current in FINAL_STATES or (current == "descartado" and manual_final):
        return Transition(current, None)
    if minutes_to_kickoff < cutoff_min:                       # RF-13
        if current in ("vigilancia", "alertado"):
            return Transition("caducado", None, ("corte_10_min",))
        return Transition(current or "caducado", None, ("corte_10_min",))
    if best_edge is None:
        return Transition("descartado", None, ("sin_dato",))

    if best_edge >= min_edge - EPS and order_type != "ninguna":
        review = sorted(blockers & REVIEW_BLOCKERS)
        if review:
            return Transition("vigilancia", "REVISAR", tuple(review))
        stake = sorted(blockers & STAKE_BLOCKERS)
        if stake:
            return Transition("vigilancia", "VIGILAR", tuple(stake))
        return Transition("alertado", "APOSTAR")              # 'apostar' es transitorio: se envía y queda 'alertado'

    if best_edge >= watch_floor - EPS:
        if current in ("vigilancia", "alertado"):
            return Transition("vigilancia", None)             # bajar de alertado es silencioso (9.2)
        return Transition("vigilancia", "VIGILAR")
    return Transition("descartado", None, ("sin_edge",))
