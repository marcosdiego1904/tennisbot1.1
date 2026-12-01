"""Registro: apuestas, bankroll, exposición y export CSV (RF-15, RF-16, RF-17; ACL-18, ACL-25)."""
from __future__ import annotations

import csv
import io
from datetime import datetime

from parlaypro.db import Database
from parlaypro.edge import order_fee_usd
from parlaypro.models import FeeModel
from parlaypro.risk import drawdown, should_pause
from parlaypro.timeutil import et_date, fmt_ddmm, iso, monday_of, parse_iso, to_et

PICK_LABEL = {"u25": "Under 2.5", "u35": "Under 3.5", "u45": "Under 4.5"}


def pick_label(pick: str, home: str, away: str) -> str:
    if pick == "no_home":
        return f"{home} no gana"
    if pick == "no_away":
        return f"{away} no gana"
    return PICK_LABEL[pick]


# --- Bankroll ------------------------------------------------------------------------------------

def bankroll_latest(db: Database):
    return db.one("SELECT * FROM bankroll ORDER BY date DESC LIMIT 1")


def ensure_initial_bankroll(db: Database, initial_usd: float | None, now: datetime, tz: str) -> None:
    if bankroll_latest(db) is None and initial_usd:
        db.run("INSERT INTO bankroll(date, balance_usd, peak_usd, drawdown_pct, paused) VALUES(?,?,?,?,0)",
               (et_date(now, tz).isoformat(), initial_usd, initial_usd, 0.0))


def set_bankroll(db: Database, usd: float, now: datetime, tz: str, pause_threshold: float) -> dict:
    """/bankroll: fija el balance; el máximo solo sube. Si estaba en pausa, la reactiva (ACL-25).
    Devuelve {'paused': bool, 'entered_pause': bool, 'resumed': bool, 'peak': .., 'drawdown': ..}."""
    prev = bankroll_latest(db)
    peak = max(usd, prev["peak_usd"] if prev else usd)
    dd = drawdown(usd, peak)
    was_paused = bool(prev["paused"]) if prev else False
    if was_paused:
        paused, entered, resumed = False, False, True
    else:
        paused = should_pause(usd, peak, pause_threshold)
        entered, resumed = paused, False
    day = et_date(now, tz).isoformat()
    db.run("INSERT INTO bankroll(date, balance_usd, peak_usd, drawdown_pct, paused) VALUES(?,?,?,?,?) "
           "ON CONFLICT(date) DO UPDATE SET balance_usd=excluded.balance_usd, peak_usd=excluded.peak_usd, "
           "drawdown_pct=excluded.drawdown_pct, paused=excluded.paused", (day, usd, peak, dd, int(paused)))
    return {"paused": paused, "entered_pause": entered, "resumed": resumed, "peak": peak, "drawdown": dd,
            "balance": usd}


def daily_bankroll_row(db: Database, now: datetime, tz: str) -> None:
    """Copia el último balance al día de hoy si no hay fila (una fila por día)."""
    prev = bankroll_latest(db)
    day = et_date(now, tz).isoformat()
    if prev and prev["date"] != day:
        db.run("INSERT OR IGNORE INTO bankroll(date, balance_usd, peak_usd, drawdown_pct, paused) VALUES(?,?,?,?,?)",
               (day, prev["balance_usd"], prev["peak_usd"], prev["drawdown_pct"], prev["paused"]))


def week_bankroll(db: Database, now: datetime, tz: str) -> float | None:
    """Bankroll de la semana = balance del lunes (7.8). Sin fila hasta el lunes → la más antigua."""
    monday = monday_of(et_date(now, tz)).isoformat()
    row = db.one("SELECT balance_usd FROM bankroll WHERE date <= ? ORDER BY date DESC LIMIT 1", (monday,))
    if row is None:
        row = db.one("SELECT balance_usd FROM bankroll ORDER BY date ASC LIMIT 1")
    return row["balance_usd"] if row else None


def is_paused(db: Database) -> bool:
    r = bankroll_latest(db)
    return bool(r["paused"]) if r else False


# --- Exposición (ACL-18) -------------------------------------------------------------------------

def exposure(db: Database, fixture_id: int, kickoff: datetime, tz: str, exclude_candidate: int | None = None):
    """(abierto_partido_%, abierto_día_%, piernas_apostadas_en_el_partido). Día = día ET del inicio."""
    rows = db.q("SELECT b.stake_pct, b.candidate_id, c.fixture_id, f.kickoff_utc FROM bet b "
                "JOIN candidate c ON c.id = b.candidate_id JOIN fixture f ON f.id = c.fixture_id "
                "WHERE b.result IS NULL")
    day = et_date(kickoff, tz)
    fix = sum(r["stake_pct"] for r in rows if r["fixture_id"] == fixture_id)
    dayp = sum(r["stake_pct"] for r in rows if et_date(parse_iso(r["kickoff_utc"]), tz) == day)
    legs = len({r["candidate_id"] for r in rows if r["fixture_id"] == fixture_id
                and r["candidate_id"] != exclude_candidate})
    return fix, dayp, legs


# --- Apuestas ------------------------------------------------------------------------------------

def record_bet(db: Database, cand_id: int, contracts: float, price_c: float, order_type: str, fees: FeeModel,
               bankroll_usd: float | None, now: datetime) -> dict:
    coef = fees.maker if order_type == "limite" else fees.taker
    fee = order_fee_usd(contracts, price_c, coef)
    cost = contracts * price_c / 100.0 + fee
    pct = 100.0 * cost / bankroll_usd if bankroll_usd else 0.0
    bet_id = db.run("INSERT INTO bet(candidate_id, placed_at, contracts, avg_price_c, order_type, fee_paid_usd, "
                    "stake_pct) VALUES(?,?,?,?,?,?,?)",
                    (cand_id, iso(now), contracts, price_c, order_type, fee, pct))
    db.update_candidate(cand_id, state="apostado", updated_at=iso(now))
    return {"id": bet_id, "fee": fee, "cost": cost, "stake_pct": pct}


# --- Export CSV (RF-17) --------------------------------------------------------------------------

CSV_COLUMNS = ["Fecha", "Partido", "Pick", "Single/combo", "Prob justa sin margen (fuente, hora)", "Ajuste y motivo",
               "Prob final", "Precio pagado", "Tipo de orden", "Comisión", "Stake %", "Precio de cierre", "CLV",
               "Resultado"]


def _pct(p: float | None) -> str:
    return "" if p is None else f"{100 * p:.2f} %"


def export_rows(db: Database, tz: str) -> list[list[str]]:
    rows = db.q("SELECT c.*, f.home, f.away, f.kickoff_utc, fp.taken_at AS fair_taken_at FROM candidate c "
                "JOIN fixture f ON f.id = c.fixture_id LEFT JOIN fair_price fp ON fp.id = c.fair_price_id "
                "WHERE c.state IN ('apostado','descartado','caducado','vigilancia','alertado') "
                "ORDER BY f.kickoff_utc, c.id")
    out = []
    for c in rows:
        kickoff = parse_iso(c["kickoff_utc"])
        fair_src = ""
        if c["p_fair"] is not None:
            d = parse_iso(c["fair_taken_at"]) if c["fair_taken_at"] else None
            when = f"{fmt_ddmm(d, tz)} {to_et(d, tz):%H:%M} ET" if d else ""
            fair_src = f"{_pct(c['p_fair'])} (Pinnacle, {when})"
        adj = "0" if not c["adjust_pts"] else f"{c['adjust_pts']:+g} ({c['adjust_reason'] or ''})"
        bets = db.q("SELECT * FROM bet WHERE candidate_id=? ORDER BY id", (c["id"],))
        base = [fmt_ddmm(kickoff, tz), f"{c['home']}–{c['away']}", pick_label(c["pick"], c["home"], c["away"]),
                "Single", fair_src, adj, _pct(c["p_final"])]
        if not bets:
            out.append(base + ["No apostado", "", "", "", "", "", ""])
            continue
        for b in bets:
            closing = "" if b["closing_kalshi_c"] is None else f"{b['closing_kalshi_c']:g}¢"
            clv = "" if b["clv_kalshi_c"] is None else f"{b['clv_kalshi_c']:+g}¢"
            if b["result"] is None:
                res = "Abierta"
            else:
                word = {"win": "Gana", "loss": "Pierde", "void": "Nula"}[b["result"]]
                res = f"{word}, {'+' if (b['pnl_usd'] or 0) >= 0 else '−'}${abs(b['pnl_usd'] or 0):.2f}"
            out.append(base + [f"{b['avg_price_c']:g}¢ × {b['contracts']:g}",
                               "Límite" if b["order_type"] == "limite" else "Mercado",
                               f"${b['fee_paid_usd']:.2f}", f"{b['stake_pct']:.2f} %", closing, clv, res])
    return out


def export_csv(db: Database, tz: str) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_COLUMNS)
    w.writerows(export_rows(db, tz))
    return buf.getvalue()
