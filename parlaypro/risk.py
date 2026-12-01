"""Stake ⅛ Kelly con topes y reducciones (spec 7.8; ACL-16..19). Puro."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

from parlaypro.models import Stake

EPS = 1e-9


@dataclass(frozen=True, slots=True)
class RiskParams:
    kelly_divisor: float = 8
    max_stake_pct: float = 1.5
    max_fixture_pct: float = 3.0
    max_day_pct: float = 8.0
    min_stake_pct: float = 0.1
    max_legs_per_fixture: int = 2
    unconfirmed_multiplier: float = 0.5
    low_volume_ratio: float = 0.5
    pause_drawdown: float = 0.20

    @classmethod
    def from_config(cls, cfg) -> "RiskParams":
        r = cfg.risk
        return cls(r.kelly_divisor, r.max_stake_pct, r.max_fixture_pct, r.max_day_pct, r.min_stake_pct,
                   r.max_legs_per_fixture, r.unconfirmed_multiplier, r.low_volume_ratio, r.pause_drawdown)


def kelly_fraction(p_final: float, cost: float) -> float:
    """f = (p − c) / (1 − c), c en dólares (precio + comisión por contrato)."""
    if cost >= 1.0:
        return 0.0
    return (p_final - cost) / (1.0 - cost)


def size(
    p_final: float,
    cost_c: float,
    prm: RiskParams,
    *,
    bankroll_usd: float | None,
    flags: Iterable[str] = (),
    open_fixture_pct: float = 0.0,
    open_day_pct: float = 0.0,
    legs_in_fixture: int = 0,
    paused: bool = False,
    review_multiplier: float = 1.0,
) -> Stake:
    """stake% = min(f/8, 1.5 %) × m × review, recortado al hueco del partido y del día (7.8, ACL-19)."""
    flags = set(flags)
    blockers: list[str] = []
    reasons: list[str] = []
    if bankroll_usd is None or bankroll_usd <= 0:
        blockers.append("sin_bankroll")
    if paused:
        blockers.append("pausa")
    c = cost_c / 100.0
    f = kelly_fraction(p_final, c)
    if f <= 0:
        return Stake(0.0, 0.0, 0, ("sin_edge",), tuple(blockers))
    pct = min(100.0 * f / prm.kelly_divisor, prm.max_stake_pct)
    if pct >= prm.max_stake_pct - EPS:
        reasons.append("tope_1.5")
    if flags & {"sin_confirmar", "fuente_no_sharp"}:
        pct *= prm.unconfirmed_multiplier          # una sola vez aunque haya las dos
        reasons.append("mitad_sin_confirmar")
    if review_multiplier != 1.0:
        pct *= review_multiplier
        reasons.append("revision_100")
    if legs_in_fixture >= prm.max_legs_per_fixture:
        blockers.append("max_piernas")
    room_fixture = round(prm.max_fixture_pct - open_fixture_pct, 9)
    room_day = round(prm.max_day_pct - open_day_pct, 9)
    if pct > room_fixture + EPS:
        pct = max(0.0, room_fixture)
        reasons.append("tope_partido")
    if pct > room_day + EPS:
        pct = max(0.0, room_day)
        reasons.append("tope_diario")
    if pct < prm.min_stake_pct - EPS:
        if "tope_diario" in reasons:
            blockers.append("tope_diario")
        elif "tope_partido" in reasons:
            blockers.append("tope_partido")
        else:
            blockers.append("stake_minimo")
        pct = 0.0
    if blockers:
        return Stake(0.0, 0.0, 0, tuple(reasons), tuple(dict.fromkeys(blockers)))
    usd = pct / 100.0 * bankroll_usd
    contracts = math.floor(round(usd / c, 9))
    if contracts <= 0:
        return Stake(0.0, 0.0, 0, tuple(reasons), ("stake_minimo",))
    return Stake(pct, usd, contracts, tuple(reasons), ())


def low_volume(top_ask_size: float, stake_contracts: int, ratio: float) -> bool:
    """7.3: flag si el tamaño en el mejor ask < ratio × contratos del stake."""
    return stake_contracts > 0 and top_ask_size < ratio * stake_contracts - EPS


def drawdown(balance: float, peak: float) -> float:
    return 0.0 if peak <= 0 else (peak - balance) / peak


def should_pause(balance: float, peak: float, threshold: float) -> bool:
    return drawdown(balance, peak) >= threshold - EPS
