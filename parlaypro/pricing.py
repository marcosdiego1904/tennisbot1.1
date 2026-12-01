"""Precio justo: de-vig multiplicativo, λ y unders por Poisson (spec 7.1, 7.2; ACL-12, ACL-13). Puro."""
from __future__ import annotations

import math
from typing import Sequence

from parlaypro.models import FairPrice


def devig(odds: Sequence[float]) -> tuple[list[float], float]:
    """p_i = (1/o_i) / Σ 1/o_j ; overround = Σ 1/o_j (7.1)."""
    if any(o is None or o <= 1.0 for o in odds):
        raise ValueError(f"cuotas no válidas: {odds}")
    inv = [1.0 / o for o in odds]
    s = sum(inv)
    return [x / s for x in inv], s


def poisson_pmf(k: int, lam: float) -> float:
    if k < 0:
        return 0.0
    return math.exp(-lam) * lam**k / math.factorial(k)


def poisson_cdf(k: int, lam: float) -> float:
    """P(G ≤ k | λ)."""
    if k < 0:
        return 0.0
    return sum(poisson_pmf(i, lam) for i in range(k + 1))


def _is_int(x: float) -> bool:
    return abs(x - round(x)) < 1e-9


def _is_quarter(x: float) -> bool:
    frac = x - math.floor(x)
    return abs(frac - 0.25) < 1e-9 or abs(frac - 0.75) < 1e-9


def _half_under(line: float, lam: float) -> tuple[float, float]:
    """(p_ganar, p_perder) de un under a una línea .5 o entera (ACL-12)."""
    if _is_int(line):
        n = int(round(line))
        win = poisson_cdf(n - 1, lam)          # G < n
        push = poisson_pmf(n, lam)             # G = n → devolución
        return win, 1.0 - win - push
    k = math.floor(line)
    win = poisson_cdf(k, lam)                  # G ≤ k  ⇔ G < line
    return win, 1.0 - win


def under_implied(line: float, lam: float) -> float:
    """Probabilidad implícita justa del under a `line` dado λ: W / (W + L) (7.2)."""
    halves = [line - 0.25, line + 0.25] if _is_quarter(line) else [line]
    outcomes = [_half_under(h, lam) for h in halves]
    w = sum(o[0] for o in outcomes) / len(outcomes)
    l = sum(o[1] for o in outcomes) / len(outcomes)
    return w / (w + l)


def solve_lambda(line: float, p_under: float, lo: float = 0.2, hi: float = 6.0, tol: float = 1e-6) -> float | None:
    """Bisección en [lo, hi] hasta under_implied(line, λ) = p_under. None si no hay solución en el intervalo."""
    f_lo, f_hi = under_implied(line, lo), under_implied(line, hi)
    # under_implied es decreciente en λ
    if not (f_hi - tol <= p_under <= f_lo + tol):
        return None
    a, b = lo, hi
    for _ in range(200):
        mid = (a + b) / 2
        if under_implied(line, mid) > p_under:
            a = mid
        else:
            b = mid
        if b - a < tol * 1e-3:
            break
    return (a + b) / 2


def unders_from_lambda(lam: float, main_line: float, p_under_main: float) -> dict[str, float]:
    """U2.5/U3.5/U4.5 = P(G ≤ 2/3/4). Si la línea principal es una de ellas, se usa su p_under directamente (ACL-13)."""
    out = {"u25": poisson_cdf(2, lam), "u35": poisson_cdf(3, lam), "u45": poisson_cdf(4, lam)}
    direct = {2.5: "u25", 3.5: "u35", 4.5: "u45"}
    for line, key in direct.items():
        if abs(main_line - line) < 1e-9:
            out[key] = p_under_main
    return out


def compute_fair(
    h2h: tuple[float, float, float] | None,
    totals: tuple[float, float, float] | None,
    *,
    overround_h2h_max: float = 1.06,
    lambda_lo: float = 0.2,
    lambda_hi: float = 6.0,
    lambda_tol: float = 1e-6,
) -> FairPrice:
    """h2h = (local, empate, visitante); totals = (línea, over, under). Cualquiera puede faltar."""
    flags: list[str] = []
    p_home = p_draw = p_away = ov_h2h = None
    if h2h is not None:
        (p_home, p_draw, p_away), ov_h2h = devig(h2h)
        if ov_h2h > overround_h2h_max:
            flags.append("overround_alto")
    lam = main_line = ov_tot = None
    unders: dict[str, float | None] = {"u25": None, "u35": None, "u45": None}
    if totals is not None:
        main_line, over, under = totals
        (_, p_under), ov_tot = devig((over, under))
        lam = solve_lambda(main_line, p_under, lambda_lo, lambda_hi, lambda_tol)
        if lam is None:
            flags.append("lambda_sin_solucion")
        else:
            unders = dict(unders_from_lambda(lam, main_line, p_under))
    return FairPrice(
        p_home=p_home, p_draw=p_draw, p_away=p_away, overround_h2h=ov_h2h, overround_totals=ov_tot,
        lam=lam, main_line=main_line, p_u25=unders["u25"], p_u35=unders["u35"], p_u45=unders["u45"],
        flags=tuple(flags),
    )
