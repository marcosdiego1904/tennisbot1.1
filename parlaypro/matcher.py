"""Emparejado Kalshi ↔ The Odds API (spec 10.1, RF-03; ACL-06). Nombre canónico = nombre de The Odds API.

Un emparejado `fuzzy` nunca produce APOSTAR: solo una sugerencia REVISAR con el comando /alias listo.
"""
from __future__ import annotations

import string
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable

from rapidfuzz import fuzz

from parlaypro.models import KalshiEvent, OddsEvent

_PUNCT = str.maketrans("", "", string.punctuation + "´`’‘")


def normalize(name: str, strip_suffixes: Iterable[str] = ("fc", "cf", "afc", "sc", "ac", "ssc", "1.", "as")) -> str:
    """minúsculas → sin acentos → quitar tokens-sufijo (antes de la puntuación) → sin puntuación (10.1.1)."""
    s = name.lower().translate(str.maketrans("", "", "´`’‘'"))      # antes de NFKD: "´" se descompone en espacio
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    strip = set(strip_suffixes)
    tokens = [t for t in s.split() if t not in strip and t.rstrip(".") not in strip]
    cleaned = [t.translate(_PUNCT) for t in tokens]
    return " ".join(t for t in cleaned if t)


class AliasBook:
    """Índices en memoria de team_alias."""

    def __init__(self, rows: Iterable, strip_suffixes: Iterable[str]):
        self.strip = tuple(strip_suffixes)
        self.kalshi_uuid: dict[str, str] = {}
        self.kalshi_code: dict[tuple[str, str], str] = {}
        self.kalshi_name: dict[tuple[str, str], str] = {}
        self.odds_name: dict[tuple[str, str], str] = {}
        for r in rows:
            self.add(r["canonical_name"], r["league"], r["source"], r["alias_kind"], r["alias"])

    def add(self, canonical: str, league: str, source: str, kind: str, alias: str) -> None:
        if source == "kalshi" and kind == "uuid":
            self.kalshi_uuid[alias] = canonical
        elif source == "kalshi" and kind == "code":
            self.kalshi_code[(league, alias.upper())] = canonical
        elif source == "kalshi":
            self.kalshi_name[(league, normalize(alias, self.strip))] = canonical
        else:
            self.odds_name[(league, normalize(alias, self.strip))] = canonical

    def kalshi(self, league: str, code: str, name: str, uuid: str | None) -> tuple[str | None, str]:
        if uuid and uuid in self.kalshi_uuid:
            return self.kalshi_uuid[uuid], "uuid"
        if (league, code.upper()) in self.kalshi_code:
            return self.kalshi_code[(league, code.upper())], "code"
        n = normalize(name, self.strip)
        if (league, n) in self.kalshi_name:
            return self.kalshi_name[(league, n)], "name"
        return None, ""

    def odds(self, league: str, name: str) -> str | None:
        return self.odds_name.get((league, normalize(name, self.strip)))


@dataclass(frozen=True, slots=True)
class LinkResult:
    odds_event: OddsEvent
    kalshi: KalshiEvent | None
    confidence: str              # exact | alias | fuzzy | none
    kickoff_diff_min: float | None
    problem: str = ""            # texto para REVISAR
    suggestions: tuple[str, ...] = ()   # comandos /alias listos para copiar
    learned_uuids: tuple[tuple[str, str], ...] = ()   # (uuid, canónico) para guardar si el enlace es bueno


def acceptable(confidence: str, kickoff_diff_min: float | None, confirmed: bool, max_diff: float) -> bool:
    """Solo exact/alias con hora ≤ 15 min, o confirmado a mano, puede alertar (spec §6 match_link)."""
    if confirmed:
        return True
    return confidence in ("exact", "alias") and kickoff_diff_min is not None and kickoff_diff_min <= max_diff


def _diff_min(a: datetime | None, b: datetime | None) -> float | None:
    if a is None or b is None:
        return None
    return abs((a - b).total_seconds()) / 60.0


def link_event(league: str, ev: OddsEvent, kalshi_events: list[KalshiEvent], book: AliasBook, *,
               max_diff_min: float = 15, fuzzy_min: float = 90) -> LinkResult:
    o_home, o_away = book.odds(league, ev.home_team), book.odds(league, ev.away_team)
    n_home, n_away = normalize(ev.home_team, book.strip), normalize(ev.away_team, book.strip)
    nearby = [k for k in kalshi_events if k.kickoff_utc is None
              or abs(k.kickoff_utc - ev.commence_time) <= timedelta(days=1)]

    best_fuzzy: tuple[float, KalshiEvent] | None = None
    for k in nearby:
        k_home, how_h = book.kalshi(league, k.home_code, k.home_name, k.home_uuid)
        k_away, how_a = book.kalshi(league, k.away_code, k.away_name, k.away_uuid)
        same_h = (k_home is not None and k_home in (o_home, ev.home_team)) or normalize(k.home_name, book.strip) == n_home
        same_a = (k_away is not None and k_away in (o_away, ev.away_team)) or normalize(k.away_name, book.strip) == n_away
        diff = _diff_min(k.kickoff_utc, ev.commence_time)
        if same_h and same_a:
            exact = normalize(k.home_name, book.strip) == n_home and normalize(k.away_name, book.strip) == n_away
            learned = tuple((u, c) for u, c in ((k.home_uuid, ev.home_team), (k.away_uuid, ev.away_team)) if u)
            if diff is None or diff > max_diff_min:
                return LinkResult(ev, k, "alias" if not exact else "exact", diff,
                                  problem=f"la hora no cuadra ({_fmt_diff(diff)}), ¿aplazado?")
            return LinkResult(ev, k, "exact" if exact else "alias", diff, learned_uuids=learned)
        swapped_h = (k_away is not None and k_away in (o_home, ev.home_team)) or normalize(k.away_name, book.strip) == n_home
        swapped_a = (k_home is not None and k_home in (o_away, ev.away_team)) or normalize(k.home_name, book.strip) == n_away
        if swapped_h and swapped_a:
            return LinkResult(ev, k, "none", diff, problem="local y visitante invertidos entre Kalshi y The Odds API")
        score = min(_sim(normalize(k.home_name, book.strip), n_home), _sim(normalize(k.away_name, book.strip), n_away))
        if diff is not None and diff <= max_diff_min and (best_fuzzy is None or score > best_fuzzy[0]):
            best_fuzzy = (score, k)

    if best_fuzzy and best_fuzzy[0] >= fuzzy_min:
        k = best_fuzzy[1]
        sugg = []
        if book.kalshi(league, k.home_code, k.home_name, k.home_uuid)[0] is None:
            sugg.append(f"/alias {k.home_name} = {ev.home_team}")
        if book.kalshi(league, k.away_code, k.away_name, k.away_uuid)[0] is None:
            sugg.append(f"/alias {k.away_name} = {ev.away_team}")
        return LinkResult(ev, k, "fuzzy", _diff_min(k.kickoff_utc, ev.commence_time),
                          problem=f"¿{k.home_name} – {k.away_name} = {ev.home_team} – {ev.away_team}?",
                          suggestions=tuple(sugg))
    return LinkResult(ev, None, "none", None)


def _sim(a: str, b: str) -> float:
    return max(fuzz.token_sort_ratio(a, b), fuzz.token_set_ratio(a, b))


def _fmt_diff(diff: float | None) -> str:
    return "sin hora en Kalshi" if diff is None else f"{diff:.0f} min de diferencia"
