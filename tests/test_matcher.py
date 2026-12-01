"""T8 de docs/TESTS.md (spec 9.5, 10.1; ACL-06)."""
from datetime import datetime, timedelta, timezone

from parlaypro.matcher import AliasBook, acceptable, link_event, normalize
from parlaypro.models import KalshiEvent, OddsEvent

UTC = timezone.utc
K = datetime(2026, 12, 5, 12, 30, tzinfo=UTC)


def kev(home_code, away_code, home_name, away_name, kickoff=K, league="epl"):
    return KalshiEvent(league, f"26DEC05{home_code}{away_code}", "2026-12-05", home_code, away_code, home_name,
                       away_name, None, None, kickoff, {}, False)


def book(rows=()):
    return AliasBook([dict(canonical_name=c, league=l, source=s, alias_kind=k, alias=a) for c, l, s, k, a in rows],
                     ["fc", "cf", "afc", "sc", "ac", "ssc", "1.", "as"])


def test_normalize():
    assert normalize("1. FC Köln") == "koln"
    assert normalize("M´gladbach") == "mgladbach"
    assert normalize("AC Milan") == "milan"
    assert normalize("Atlético") == "atletico"


def test_exact_por_nombre():
    r = link_event("epl", OddsEvent("e", "soccer_epl", K, "Chelsea", "Liverpool"), [kev("CFC", "LFC", "Chelsea", "Liverpool")], book())
    assert r.confidence == "exact" and acceptable(r.confidence, r.kickoff_diff_min, False, 15)


def test_alias_por_codigo():
    b = book([("Manchester City", "epl", "kalshi", "code", "MCI"), ("Arsenal", "epl", "kalshi", "code", "ARS")])
    r = link_event("epl", OddsEvent("e", "soccer_epl", K, "Manchester City", "Arsenal"),
                   [kev("MCI", "ARS", "Man City", "Arsenal")], b)
    assert r.confidence == "alias"


def test_fuzzy_sugiere_alias():
    ev = OddsEvent("e", "soccer_spain_la_liga", K, "Atletico Madrid", "Getafe")
    r = link_event("laliga", ev, [kev("ATM", "GET", "Atlético", "Getafe", league="laliga")], book())
    assert r.confidence == "fuzzy" and not acceptable(r.confidence, r.kickoff_diff_min, False, 15)
    assert "/alias Atlético = Atletico Madrid" in r.suggestions
    assert acceptable(r.confidence, r.kickoff_diff_min, True, 15)        # confirmado a mano


def test_hora_no_cuadra():
    b = book([("Paris Saint Germain", "ligue1", "kalshi", "code", "PSG"), ("Lille", "ligue1", "kalshi", "code", "LIL")])
    ev = OddsEvent("e", "soccer_france_ligue_one", K, "Paris Saint Germain", "Lille")
    r = link_event("ligue1", ev, [kev("PSG", "LIL", "PSG", "Lille", K + timedelta(minutes=120), "ligue1")], b)
    assert "hora no cuadra" in r.problem and not acceptable(r.confidence, r.kickoff_diff_min, False, 15)


def test_invertido():
    r = link_event("epl", OddsEvent("e", "soccer_epl", K, "Liverpool", "Chelsea"), [kev("CFC", "LFC", "Chelsea", "Liverpool")], book())
    assert r.confidence == "none" and "invertidos" in r.problem


def test_codigo_por_liga():
    b = book([("Parma", "seriea", "kalshi", "code", "PAR"), ("Paris FC", "ligue1", "kalshi", "code", "PAR")])
    assert b.kalshi("ligue1", "PAR", "Paris FC", None)[0] == "Paris FC"
    assert b.kalshi("seriea", "PAR", "Parma Calcio", None)[0] == "Parma"
