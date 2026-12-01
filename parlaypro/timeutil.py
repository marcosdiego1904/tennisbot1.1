"""Horas: todo se guarda en UTC; se muestra en ET (RNF-07)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

UTC = timezone.utc
ET = ZoneInfo("America/New_York")

_DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
_MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def utcnow() -> datetime:
    return datetime.now(UTC)


def parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        raise ValueError("datetime sin zona horaria")
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def to_et(dt: datetime, tz: str | None = None) -> datetime:
    return dt.astimezone(ZoneInfo(tz) if tz else ET)


def et_date(dt: datetime, tz: str | None = None) -> date:
    return to_et(dt, tz).date()


def fmt_kickoff(dt: datetime, tz: str | None = None) -> str:
    """'sáb 5 dic 07:30 ET'"""
    d = to_et(dt, tz)
    return f"{_DIAS[d.weekday()]} {d.day} {_MESES[d.month - 1]} {d:%H:%M} ET"


def fmt_take(dt: datetime, tz: str | None = None) -> str:
    """'4 dic 13:02 ET'"""
    d = to_et(dt, tz)
    return f"{d.day} {_MESES[d.month - 1]} {d:%H:%M} ET"


def fmt_ddmm(dt: datetime, tz: str | None = None) -> str:
    d = to_et(dt, tz)
    return f"{d:%d/%m}"


def et_at(day: date, hhmm: str, tz: str | None = None) -> datetime:
    """Fecha ET + 'HH:MM' → datetime UTC."""
    h, m = (int(x) for x in hhmm.split(":"))
    local = datetime(day.year, day.month, day.day, h, m, tzinfo=ZoneInfo(tz) if tz else ET)
    return local.astimezone(UTC)


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())
