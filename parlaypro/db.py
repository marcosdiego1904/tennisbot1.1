"""SQLite: esquema (spec §6 + ACL-06/28) y repositorios. Las tomas solo se insertan (inmutables)."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from parlaypro.config import ROOT
from parlaypro.models import KalshiMarket, KalshiQuote, OddsSnapshotData
from parlaypro.timeutil import iso, parse_iso

DEFAULT_DB_PATH = ROOT / "data" / "parlaypro.db"

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS team_alias (
  id INTEGER PRIMARY KEY, canonical_name TEXT NOT NULL, league TEXT NOT NULL,
  source TEXT NOT NULL CHECK (source IN ('oddsapi','kalshi')),
  alias_kind TEXT NOT NULL DEFAULT 'name' CHECK (alias_kind IN ('name','code','uuid')),
  alias TEXT NOT NULL,
  UNIQUE (source, alias_kind, league, alias));

CREATE TABLE IF NOT EXISTS fixture (
  id INTEGER PRIMARY KEY, league TEXT NOT NULL, home TEXT NOT NULL, away TEXT NOT NULL,
  kickoff_utc TEXT NOT NULL, oddsapi_event_id TEXT UNIQUE, kalshi_event_ticker TEXT,
  oddsapi_home TEXT, oddsapi_away TEXT,
  is_knockout INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'programado' CHECK (status IN ('programado','aplazado','jugado')));

CREATE TABLE IF NOT EXISTS match_link (
  fixture_id INTEGER PRIMARY KEY REFERENCES fixture(id),
  confidence TEXT NOT NULL CHECK (confidence IN ('exact','alias','fuzzy','none')),
  kickoff_diff_min REAL, confirmed_by_user INTEGER NOT NULL DEFAULT 0, details TEXT, kalshi_suffix TEXT);

CREATE TABLE IF NOT EXISTS kalshi_market (
  ticker TEXT PRIMARY KEY, fixture_id INTEGER REFERENCES fixture(id), series_ticker TEXT NOT NULL,
  kind TEXT NOT NULL, line REAL, rules_text_hash TEXT NOT NULL, counts_extra_time INTEGER NOT NULL,
  fee_type TEXT, fee_multiplier REAL, team_uuid TEXT, first_seen TEXT, last_seen TEXT);

CREATE TABLE IF NOT EXISTS odds_snapshot (
  id INTEGER PRIMARY KEY, fixture_id INTEGER NOT NULL REFERENCES fixture(id), taken_at TEXT NOT NULL,
  take_kind TEXT NOT NULL, pinnacle_last_update TEXT, market TEXT NOT NULL CHECK (market IN ('h2h','totals')),
  line REAL, price_home REAL, price_draw REAL, price_away REAL, price_over REAL, price_under REAL,
  credits_remaining INTEGER);

CREATE TABLE IF NOT EXISTS kalshi_quote (
  id INTEGER PRIMARY KEY, ticker TEXT NOT NULL, taken_at TEXT NOT NULL,
  yes_bid INTEGER, no_bid INTEGER, yes_ask INTEGER, no_ask INTEGER,
  yes_bid_size REAL, no_bid_size REAL, yes_ask_size REAL, volume_24h REAL, last_price INTEGER, depth_json TEXT);
CREATE INDEX IF NOT EXISTS ix_quote_ticker ON kalshi_quote (ticker, taken_at);

CREATE TABLE IF NOT EXISTS fair_price (
  id INTEGER PRIMARY KEY, fixture_id INTEGER NOT NULL, h2h_snapshot_id INTEGER, totals_snapshot_id INTEGER,
  p_home REAL, p_draw REAL, p_away REAL, overround_h2h REAL, overround_totals REAL,
  lambda REAL, main_line REAL, p_u25 REAL, p_u35 REAL, p_u45 REAL, p_no_home REAL, p_no_away REAL,
  flags TEXT NOT NULL DEFAULT '[]', take_kind TEXT, taken_at TEXT, pinnacle_last_update TEXT, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS candidate (
  id INTEGER PRIMARY KEY, fixture_id INTEGER NOT NULL REFERENCES fixture(id), pick TEXT NOT NULL,
  fair_price_id INTEGER, kalshi_quote_ids TEXT, route TEXT, p_fair REAL,
  adjust_pts REAL NOT NULL DEFAULT 0, adjust_reason TEXT, adjust_at TEXT, p_final REAL,
  exec_price_c INTEGER, fee_taker_c REAL, fee_maker_c REAL, edge_taker REAL, edge_limit REAL,
  order_type TEXT, limit_price_c INTEGER, max_price_taker_c INTEGER, max_price_limit_c INTEGER,
  alerted_max_taker_c INTEGER, alerted_max_limit_c INTEGER,
  stake_pct REAL, stake_usd REAL, contracts INTEGER, flags TEXT NOT NULL DEFAULT '[]',
  state TEXT NOT NULL, manual_final INTEGER NOT NULL DEFAULT 0, discard_reason TEXT,
  sin_confirmar INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL,
  UNIQUE (fixture_id, pick));

CREATE TABLE IF NOT EXISTS candidate_eval (
  id INTEGER PRIMARY KEY, candidate_id INTEGER NOT NULL, evaluated_at TEXT NOT NULL,
  fair_price_id INTEGER, kalshi_quote_ids TEXT NOT NULL, ask_c INTEGER, p_fair REAL,
  payload_json TEXT NOT NULL, state_after TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS adjustment (
  id INTEGER PRIMARY KEY, candidate_id INTEGER NOT NULL, created_at TEXT NOT NULL,
  pts REAL NOT NULL, reason TEXT NOT NULL, accepted INTEGER NOT NULL, retired_at TEXT);

CREATE TABLE IF NOT EXISTS bet (
  id INTEGER PRIMARY KEY, candidate_id INTEGER NOT NULL REFERENCES candidate(id), placed_at TEXT NOT NULL,
  contracts REAL NOT NULL, avg_price_c REAL NOT NULL, order_type TEXT NOT NULL, fee_paid_usd REAL NOT NULL,
  stake_pct REAL NOT NULL, closing_kalshi_c REAL, closing_kalshi_flag TEXT, closing_fair_p REAL,
  clv_kalshi_c REAL, clv_fair_pts REAL, result TEXT CHECK (result IN ('win','loss','void')), pnl_usd REAL,
  settled_at TEXT);

CREATE TABLE IF NOT EXISTS bankroll (
  date TEXT PRIMARY KEY, balance_usd REAL NOT NULL, peak_usd REAL NOT NULL,
  drawdown_pct REAL NOT NULL, paused INTEGER NOT NULL);

CREATE TABLE IF NOT EXISTS alert_log (
  id INTEGER PRIMARY KEY, candidate_id INTEGER, type TEXT NOT NULL, sent_at TEXT NOT NULL,
  message_hash TEXT NOT NULL, UNIQUE (type, message_hash));

CREATE TABLE IF NOT EXISTS job_run (
  key TEXT PRIMARY KEY, kind TEXT NOT NULL, scheduled_for TEXT NOT NULL, started_at TEXT, finished_at TEXT,
  status TEXT NOT NULL, error TEXT);

CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def _dump(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, default=str)


class Database:
    def __init__(self, path: str | os.PathLike | None = None):
        p = str(path or os.getenv("PARLAYPRO_DB_PATH") or DEFAULT_DB_PATH)
        if p != ":memory:":
            Path(p).parent.mkdir(parents=True, exist_ok=True)
        self.path = p
        self.conn = sqlite3.connect(p, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        if p != ":memory:":
            self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    # --- utilidades ------------------------------------------------------------------------------
    def q(self, sql: str, args: Iterable = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, tuple(args)).fetchall()

    def one(self, sql: str, args: Iterable = ()) -> sqlite3.Row | None:
        return self.conn.execute(sql, tuple(args)).fetchone()

    def run(self, sql: str, args: Iterable = ()) -> int:
        cur = self.conn.execute(sql, tuple(args))
        return cur.lastrowid

    def tx(self):
        return _Tx(self.conn)

    # --- settings --------------------------------------------------------------------------------
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return row["value"] if row else default

    def set_setting(self, key: str, value: Any) -> None:
        self.run("INSERT INTO settings(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (key, str(value)))

    # --- alias -----------------------------------------------------------------------------------
    def add_alias(self, canonical: str, league: str, source: str, kind: str, alias: str) -> bool:
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO team_alias(canonical_name, league, source, alias_kind, alias) VALUES(?,?,?,?,?)",
            (canonical, league, source, kind, alias))
        return cur.rowcount > 0

    def aliases(self) -> list[sqlite3.Row]:
        return self.q("SELECT * FROM team_alias")

    # --- fixtures --------------------------------------------------------------------------------
    def upsert_fixture(self, *, league: str, home: str, away: str, kickoff: datetime, oddsapi_event_id: str,
                       oddsapi_home: str, oddsapi_away: str, is_knockout: bool) -> int:
        row = self.one("SELECT id FROM fixture WHERE oddsapi_event_id=?", (oddsapi_event_id,))
        if row:
            self.run("UPDATE fixture SET home=?, away=?, kickoff_utc=?, oddsapi_home=?, oddsapi_away=?, "
                     "is_knockout=? WHERE id=?",
                     (home, away, iso(kickoff), oddsapi_home, oddsapi_away, int(is_knockout), row["id"]))
            return row["id"]
        return self.run(
            "INSERT INTO fixture(league, home, away, kickoff_utc, oddsapi_event_id, oddsapi_home, oddsapi_away, "
            "is_knockout) VALUES(?,?,?,?,?,?,?,?)",
            (league, home, away, iso(kickoff), oddsapi_event_id, oddsapi_home, oddsapi_away, int(is_knockout)))

    def fixture(self, fixture_id: int) -> sqlite3.Row | None:
        return self.one("SELECT * FROM fixture WHERE id=?", (fixture_id,))

    def fixture_by_event(self, event_id: str) -> sqlite3.Row | None:
        return self.one("SELECT * FROM fixture WHERE oddsapi_event_id=?", (event_id,))

    def upcoming_fixtures(self, now: datetime, until: datetime, league: str | None = None) -> list[sqlite3.Row]:
        sql = "SELECT * FROM fixture WHERE kickoff_utc > ? AND kickoff_utc <= ? AND status='programado'"
        args: list[Any] = [iso(now), iso(until)]
        if league:
            sql += " AND league=?"
            args.append(league)
        return self.q(sql + " ORDER BY kickoff_utc", args)

    def set_fixture_kalshi(self, fixture_id: int, suffix: str | None) -> None:
        self.run("UPDATE fixture SET kalshi_event_ticker=? WHERE id=?", (suffix, fixture_id))

    # --- match_link ------------------------------------------------------------------------------
    def upsert_link(self, fixture_id: int, confidence: str, diff_min: float | None, details: str,
                    suffix: str | None) -> None:
        self.run(
            "INSERT INTO match_link(fixture_id, confidence, kickoff_diff_min, details, kalshi_suffix) VALUES(?,?,?,?,?) "
            "ON CONFLICT(fixture_id) DO UPDATE SET confidence=excluded.confidence, "
            "kickoff_diff_min=excluded.kickoff_diff_min, details=excluded.details, kalshi_suffix=excluded.kalshi_suffix, "
            "confirmed_by_user=CASE WHEN match_link.kalshi_suffix IS excluded.kalshi_suffix "
            "THEN match_link.confirmed_by_user ELSE 0 END",
            (fixture_id, confidence, diff_min, details, suffix))

    def link(self, fixture_id: int) -> sqlite3.Row | None:
        return self.one("SELECT * FROM match_link WHERE fixture_id=?", (fixture_id,))

    # --- mercados y cotizaciones -----------------------------------------------------------------
    def upsert_market(self, fixture_id: int | None, m: KalshiMarket, fee_type: str | None,
                      fee_mult: float | None, now: datetime) -> tuple[bool, str | None]:
        """Devuelve (nuevo, hash_anterior_si_cambió) para detectar cambios de reglas (ACL-08)."""
        row = self.one("SELECT rules_text_hash FROM kalshi_market WHERE ticker=?", (m.ticker,))
        if row is None:
            self.run("INSERT INTO kalshi_market(ticker, fixture_id, series_ticker, kind, line, rules_text_hash, "
                     "counts_extra_time, fee_type, fee_multiplier, team_uuid, first_seen, last_seen) "
                     "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                     (m.ticker, fixture_id, m.series_ticker, m.kind, m.line, m.rules_text_hash,
                      int(m.counts_extra_time), fee_type, fee_mult, m.team_uuid, iso(now), iso(now)))
            return True, None
        self.run("UPDATE kalshi_market SET fixture_id=?, kind=?, line=?, rules_text_hash=?, counts_extra_time=?, "
                 "fee_type=?, fee_multiplier=?, last_seen=? WHERE ticker=?",
                 (fixture_id, m.kind, m.line, m.rules_text_hash, int(m.counts_extra_time), fee_type, fee_mult,
                  iso(now), m.ticker))
        changed = row["rules_text_hash"] if row["rules_text_hash"] != m.rules_text_hash else None
        return False, changed

    def markets_for_fixture(self, fixture_id: int) -> dict[str, sqlite3.Row]:
        return {r["kind"]: r for r in self.q("SELECT * FROM kalshi_market WHERE fixture_id=?", (fixture_id,))}

    def insert_quote(self, q: KalshiQuote) -> int:
        depth = None
        if q.yes_bid_levels or q.no_bid_levels:
            depth = _dump({"yes": [[l.price_c, l.qty] for l in q.yes_bid_levels],
                           "no": [[l.price_c, l.qty] for l in q.no_bid_levels]})
        return self.run(
            "INSERT INTO kalshi_quote(ticker, taken_at, yes_bid, no_bid, yes_ask, no_ask, yes_bid_size, no_bid_size, "
            "yes_ask_size, volume_24h, last_price, depth_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (q.ticker, iso(q.taken_at), q.yes_bid, q.no_bid, q.yes_ask, q.no_ask, q.yes_bid_size, q.no_bid_size,
             q.yes_ask_size, q.volume_24h, q.last_price, depth))

    def latest_quote(self, ticker: str) -> KalshiQuote | None:
        r = self.one("SELECT * FROM kalshi_quote WHERE ticker=? ORDER BY taken_at DESC, id DESC LIMIT 1", (ticker,))
        return quote_from_row(r) if r else None

    # --- odds ------------------------------------------------------------------------------------
    def insert_snapshot(self, fixture_id: int, s: OddsSnapshotData, take_kind: str) -> int:
        return self.run(
            "INSERT INTO odds_snapshot(fixture_id, taken_at, take_kind, pinnacle_last_update, market, line, price_home, "
            "price_draw, price_away, price_over, price_under, credits_remaining) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (fixture_id, iso(s.taken_at), take_kind, iso(s.pinnacle_last_update), s.market, s.line, s.price_home,
             s.price_draw, s.price_away, s.price_over, s.price_under, s.credits_remaining))

    def snapshot(self, snap_id: int | None) -> sqlite3.Row | None:
        return self.one("SELECT * FROM odds_snapshot WHERE id=?", (snap_id,)) if snap_id else None

    def insert_fair(self, fixture_id: int, fp, h2h_id: int | None, tot_id: int | None, take_kind: str,
                    taken_at: datetime, last_update: datetime | None, now: datetime) -> int:
        return self.run(
            "INSERT INTO fair_price(fixture_id, h2h_snapshot_id, totals_snapshot_id, p_home, p_draw, p_away, "
            "overround_h2h, overround_totals, lambda, main_line, p_u25, p_u35, p_u45, p_no_home, p_no_away, flags, "
            "take_kind, taken_at, pinnacle_last_update, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (fixture_id, h2h_id, tot_id, fp.p_home, fp.p_draw, fp.p_away, fp.overround_h2h, fp.overround_totals,
             fp.lam, fp.main_line, fp.p_u25, fp.p_u35, fp.p_u45, fp.p_no_home, fp.p_no_away, _dump(list(fp.flags)),
             take_kind, iso(taken_at), iso(last_update), iso(now)))

    def latest_fair(self, fixture_id: int) -> sqlite3.Row | None:
        return self.one("SELECT * FROM fair_price WHERE fixture_id=? ORDER BY taken_at DESC, id DESC LIMIT 1",
                        (fixture_id,))

    # --- candidatos ------------------------------------------------------------------------------
    def candidate(self, cand_id: int) -> sqlite3.Row | None:
        return self.one("SELECT * FROM candidate WHERE id=?", (cand_id,))

    def candidate_for(self, fixture_id: int, pick: str) -> sqlite3.Row | None:
        return self.one("SELECT * FROM candidate WHERE fixture_id=? AND pick=?", (fixture_id, pick))

    def ensure_candidate(self, fixture_id: int, pick: str, now: datetime) -> sqlite3.Row:
        self.run("INSERT OR IGNORE INTO candidate(fixture_id, pick, state, updated_at) VALUES(?,?,?,?)",
                 (fixture_id, pick, "nuevo", iso(now)))
        return self.candidate_for(fixture_id, pick)

    def update_candidate(self, cand_id: int, **fields: Any) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        vals = [(_dump(v) if isinstance(v, (list, tuple, dict)) else v) for v in fields.values()]
        self.run(f"UPDATE candidate SET {cols} WHERE id=?", (*vals, cand_id))

    def candidates_in_states(self, states: Iterable[str]) -> list[sqlite3.Row]:
        st = list(states)
        return self.q(f"SELECT * FROM candidate WHERE state IN ({','.join('?' * len(st))})", st)

    def insert_eval(self, cand_id: int, now: datetime, fair_id: int | None, quote_ids: list[int], ask_c: int | None,
                    p_fair: float | None, payload: dict, state_after: str) -> int:
        return self.run(
            "INSERT INTO candidate_eval(candidate_id, evaluated_at, fair_price_id, kalshi_quote_ids, ask_c, p_fair, "
            "payload_json, state_after) VALUES(?,?,?,?,?,?,?,?)",
            (cand_id, iso(now), fair_id, _dump(quote_ids), ask_c, p_fair, _dump(payload), state_after))

    def prev_eval_other_fair(self, cand_id: int, fair_id: int) -> sqlite3.Row | None:
        """Última evaluación hecha con una toma Pinnacle anterior (regla 7.7.3)."""
        return self.one(
            "SELECT e.* FROM candidate_eval e JOIN fair_price f ON f.id = e.fair_price_id "
            "WHERE e.candidate_id=? AND e.fair_price_id IS NOT NULL AND e.fair_price_id != ? "
            "AND f.taken_at < (SELECT taken_at FROM fair_price WHERE id=?) "
            "ORDER BY f.taken_at DESC, e.id DESC LIMIT 1", (cand_id, fair_id, fair_id))

    # --- alertas y trabajos ----------------------------------------------------------------------
    def claim_alert(self, type_: str, msg_hash: str, cand_id: int | None, now: datetime) -> bool:
        cur = self.conn.execute("INSERT OR IGNORE INTO alert_log(candidate_id, type, sent_at, message_hash) "
                                "VALUES(?,?,?,?)", (cand_id, type_, iso(now), msg_hash))
        return cur.rowcount > 0

    def release_alert(self, type_: str, msg_hash: str) -> None:
        self.run("DELETE FROM alert_log WHERE type=? AND message_hash=?", (type_, msg_hash))

    def job_done(self, key: str) -> bool:
        r = self.one("SELECT status FROM job_run WHERE key=?", (key,))
        return r is not None and r["status"] in ("done", "running", "skipped", "failed")

    def job_start(self, key: str, kind: str, scheduled_for: datetime, now: datetime) -> None:
        self.run("INSERT INTO job_run(key, kind, scheduled_for, started_at, status) VALUES(?,?,?,?, 'running') "
                 "ON CONFLICT(key) DO UPDATE SET started_at=excluded.started_at, status='running', error=NULL",
                 (key, kind, iso(scheduled_for), iso(now)))

    def job_finish(self, key: str, now: datetime, status: str = "done", error: str | None = None) -> None:
        self.run("UPDATE job_run SET finished_at=?, status=?, error=? WHERE key=?", (iso(now), status, error, key))

    def reset_running_jobs(self) -> None:
        """Tras un reinicio, un trabajo 'running' se cortó a medias: se deja reintentar si sigue en su ventana."""
        self.run("UPDATE job_run SET status='error', error='interrumpido por reinicio' WHERE status='running'")


class _Tx:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def __enter__(self):
        self.conn.execute("BEGIN")
        return self.conn

    def __exit__(self, exc_type, exc, tb):
        self.conn.execute("ROLLBACK" if exc_type else "COMMIT")
        return False


def quote_from_row(r: sqlite3.Row) -> KalshiQuote:
    from parlaypro.models import BookLevel
    yes = no = ()
    if r["depth_json"]:
        d = json.loads(r["depth_json"])
        yes = tuple(BookLevel(int(p), float(q)) for p, q in d.get("yes", []))
        no = tuple(BookLevel(int(p), float(q)) for p, q in d.get("no", []))
    return KalshiQuote(
        ticker=r["ticker"], taken_at=parse_iso(r["taken_at"]), yes_bid=r["yes_bid"], yes_ask=r["yes_ask"],
        no_bid=r["no_bid"], no_ask=r["no_ask"], yes_bid_size=r["yes_bid_size"] or 0.0,
        no_bid_size=r["no_bid_size"] or 0.0, yes_ask_size=r["yes_ask_size"] or 0.0,
        volume_24h=r["volume_24h"] or 0.0, last_price=r["last_price"], yes_bid_levels=yes, no_bid_levels=no,
        id=r["id"])
