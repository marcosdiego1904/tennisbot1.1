"""Planificación de tomas (spec 5.3, 8.1; ACL-26..28). `plan_jobs` y `budget_allows` son puras.

Un tick cada 60 s calcula qué trabajos *deberían* ejecutarse ahora; `job_run` en la BD evita repetirlos
tras un reinicio (RNF-10).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Iterable

from parlaypro.timeutil import et_at, et_date, iso

KIND_ORDER = {"calendar": 0, "bankroll": 1, "cutoff": 2, "sweep": 3, "dayb": 4, "lineup": 5, "reminder": 6,
              "kpoll": 7, "summary": 8}
ODDS_KINDS = {"sweep": "barrido", "dayb": "dia_antes", "lineup": "alineaciones"}
DOW = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


@dataclass(frozen=True, slots=True)
class FixtureInfo:
    id: int
    league: str
    kickoff: datetime


@dataclass(frozen=True, slots=True)
class Job:
    key: str
    kind: str
    due: datetime
    valid_until: datetime
    league: str | None = None
    fixture_ids: tuple[int, ...] = ()
    meta: dict = field(default_factory=dict, compare=False, hash=False)


def _end_of_day(d: date, tz: str) -> datetime:
    return et_at(d, "23:59", tz) + timedelta(seconds=59)


def group_kickoffs(fixtures: Iterable[FixtureInfo], within_min: float) -> list[list[FixtureInfo]]:
    """Agrupa partidos de una liga con inicio a ≤ within_min del primero del grupo (5.3 regla 1)."""
    groups: list[list[FixtureInfo]] = []
    for f in sorted(fixtures, key=lambda x: x.kickoff):
        if groups and (f.kickoff - groups[-1][0].kickoff) <= timedelta(minutes=within_min):
            groups[-1].append(f)
        else:
            groups.append([f])
    return groups


def plan_jobs(now: datetime, fixtures: list[FixtureInfo], watch_ids: set[int], active_ids: set[int], cfg,
              *, leagues: Iterable[str]) -> list[Job]:
    """Trabajos vencidos y aún válidos en `now`. watch_ids = partidos con piernas en vigilancia/alertado;
    active_ids = partidos con piernas no finales (para el corte de T−10)."""
    s, tz = cfg.schedule, cfg.timezone_display
    today = et_date(now, tz)
    jobs: list[Job] = []

    def add(job: Job):
        if job.due <= now < job.valid_until:
            jobs.append(job)

    eod = _end_of_day(today, tz)
    # Calendario + mercados Kalshi cada hora (0 créditos): recoge cambios de hora, totales que abren tarde y una
    # ODDS_API_KEY añadida después de arrancar.
    midnight = et_at(today, "00:00", tz)
    step = timedelta(minutes=s.calendar_every_min)
    idx = int((now - midnight) / step)
    cal_due = midnight + idx * step
    add(Job(f"calendar:{today}:{idx}", "calendar", cal_due, cal_due + step))
    add(Job(f"bankroll:{today}", "bankroll", et_at(today, "00:05", tz), eod))
    add(Job(f"summary:{today}", "summary", et_at(today, s.summary_time, tz), eod))

    upcoming = [f for f in fixtures if f.kickoff > now]
    horizon = now + timedelta(days=7)
    if DOW[today.weekday()] in s.sweep_days:
        for lg in leagues:
            ids = tuple(f.id for f in upcoming if f.league == lg and f.kickoff <= horizon)
            if ids:
                add(Job(f"sweep:{lg}:{today}", "sweep", et_at(today, s.sweep_time, tz), eod, lg, ids))

    by_day: dict[tuple[str, date], list[FixtureInfo]] = {}
    for f in upcoming:
        by_day.setdefault((f.league, et_date(f.kickoff, tz)), []).append(f)
    for (lg, d), fs in by_day.items():
        first = min(f.kickoff for f in fs)
        add(Job(f"dayb:{lg}:{d}", "dayb", first - timedelta(hours=s.day_before_offset_h),
                first - timedelta(minutes=s.lineup_window_start_min), lg, tuple(f.id for f in fs)))

    watched = [f for f in upcoming if f.id in watch_ids]
    for lg in {f.league for f in watched}:
        for grp in group_kickoffs([f for f in watched if f.league == lg], cfg.budget.group_kickoffs_within_min):
            g0 = grp[0].kickoff
            for off in s.lineup_offsets_min:
                due = g0 - timedelta(minutes=off)
                add(Job(f"lineup:{lg}:{iso(g0)}:{off}", "lineup", due,
                        due + timedelta(minutes=s.lineup_take_valid_min), lg, tuple(f.id for f in grp)))
    for f in watched:
        add(Job(f"reminder:{f.id}", "reminder", f.kickoff - timedelta(minutes=s.reminder_offset_min),
                f.kickoff - timedelta(minutes=s.reminder_valid_until_min), f.league, (f.id,)))
        start = f.kickoff - timedelta(minutes=max(s.lineup_offsets_min))
        end = f.kickoff - timedelta(minutes=cfg.edge.cutoff_min)
        if start <= now < end:
            bucket = int((now - start).total_seconds() // s.kalshi_poll_seconds)
            bstart = start + timedelta(seconds=bucket * s.kalshi_poll_seconds)
            add(Job(f"kpoll:{f.id}:{bucket}", "kpoll", bstart, bstart + timedelta(seconds=s.kalshi_poll_seconds),
                    f.league, (f.id,)))
    for f in fixtures:
        if f.id in active_ids:
            add(Job(f"cutoff:{f.id}", "cutoff", f.kickoff - timedelta(minutes=cfg.edge.cutoff_min),
                    f.kickoff + timedelta(hours=3), f.league, (f.id,)))
    jobs.sort(key=lambda j: (KIND_ORDER[j.kind], j.due))
    return jobs


def budget_allows(take_kind: str, remaining: int | None, reserve_min: int, cost: int = 2) -> bool:
    """RNF-02 / ACL-27: con < reserva solo alineaciones y cierre; a 0 nada."""
    if remaining is None:
        return True
    if remaining <= 0 or remaining < cost:
        return False
    if remaining < reserve_min:
        return take_kind in ("alineaciones", "cierre")
    return True
