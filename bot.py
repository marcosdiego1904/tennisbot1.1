#!/usr/bin/env python3
"""
Kalshi Auto-Exit Bot — Low-Odds Stop Loss
==========================================
The user buys events manually. This bot monitors all open YES positions
and exits automatically when a position's implied probability (yes_bid)
falls to EXIT_THRESHOLD (default 35%) and stays there for EXIT_DURATION
seconds (default 60s).

Exit rule:
  1. Every POLL_INTERVAL seconds, fetch all open YES positions from Kalshi.
  2. For each position, read the current yes_bid (= market's implied probability).
  3. If yes_bid ≤ EXIT_THRESHOLD:
       - First time: record the timestamp in SQLite and start the timer.
       - Subsequent scans: check how many seconds have elapsed.
       - If elapsed ≥ EXIT_DURATION: sell ALL contracts and clear the timer.
  4. If yes_bid > EXIT_THRESHOLD and a timer was running: reset the timer
     (the market recovered, false alarm).

Why yes_bid and not last_price?
  yes_bid is the real-time probability the market assigns to YES. If nobody
  is willing to pay more than 35¢, the market believes there is ≤35% chance
  of winning right now. last_price can be stale in illiquid markets.

CONFIGURATION  (see .env.example for the full list)
  KALSHI_API_KEY / KALSHI_API_SECRET   Required
  EXIT_THRESHOLD                       ¢ probability floor that starts the timer (default 35)
  EXIT_DURATION                        seconds below threshold before selling (default 60)
  DRY_RUN                              true = log only, no real orders (default true)
  POLL_INTERVAL                        seconds between scans (default 10)

USAGE
  cp .env.example .env   # fill in credentials
  python bot.py
  nohup python bot.py >> logs/bot.log 2>&1 &
"""

import os
import sys
import time
import uuid
import sqlite3
import base64
import logging
import datetime
import httpx
from pathlib import Path
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

# ── Load .env if present ──────────────────────────────────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ── Config ────────────────────────────────────────────────────────────────────
BASE_URL        = os.getenv("KALSHI_BASE_URL", "https://api.elections.kalshi.com/trade-api/v2")
API_KEY         = os.getenv("KALSHI_API_KEY", "")
API_SECRET      = os.getenv("KALSHI_API_SECRET", "")
POLL_INTERVAL   = int(os.getenv("POLL_INTERVAL", "10"))
DRY_RUN         = os.getenv("DRY_RUN", "true").lower() == "true"
DB_PATH         = os.getenv("DB_PATH", "data/orders.db")

# ── MASTER KILL SWITCH ────────────────────────────────────────────────────────
# Set EXECUTE_TRADES=false to disable ALL sell logic without deleting code
EXECUTE_TRADES  = os.getenv("EXECUTE_TRADES", "true").lower() == "true"

# ── Exit rule config ──────────────────────────────────────────────────────────
# EXIT_THRESHOLD: if yes_bid (market probability in cents) falls to this value
#   or below, the exit timer starts. 35 = 35% implied probability.
# EXIT_DURATION: seconds the probability must stay below the threshold before
#   the bot sells all contracts.
EXIT_THRESHOLD  = int(os.getenv("EXIT_THRESHOLD", "35"))   # cents / %
EXIT_DURATION   = int(os.getenv("EXIT_DURATION",  "60"))   # seconds

# ── Logging ───────────────────────────────────────────────────────────────────
Path("logs").mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("logs/bot.log", encoding="utf-8"),
    ],
)
log = logging.getLogger("kalshi-bot")

# ── RSA Authentication ────────────────────────────────────────────────────────
_private_key = None


def _load_key():
    global _private_key
    if _private_key is not None:
        return _private_key
    if not API_SECRET:
        raise RuntimeError("KALSHI_API_SECRET is not set.")
    pem = API_SECRET.replace("\\n", "\n").encode()
    _private_key = serialization.load_pem_private_key(pem, password=None)
    return _private_key


def _auth_headers(method: str, path: str) -> dict:
    ts = str(int(time.time() * 1000))
    message = f"{ts}{method}{path.split('?')[0]}".encode()
    sig = _load_key().sign(
        message,
        padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
        hashes.SHA256(),
    )
    return {
        "KALSHI-ACCESS-KEY": API_KEY,
        "KALSHI-ACCESS-SIGNATURE": base64.b64encode(sig).decode(),
        "KALSHI-ACCESS-TIMESTAMP": ts,
        "Content-Type": "application/json",
    }


# ── HTTP Helpers ──────────────────────────────────────────────────────────────
def _get(client: httpx.Client, path: str, params: dict = None) -> dict:
    url  = f"{BASE_URL}{path}"
    resp = client.get(url, headers=_auth_headers("GET", f"/trade-api/v2{path}"),
                      params=params, timeout=15.0)
    resp.raise_for_status()
    return resp.json()


def _post(client: httpx.Client, path: str, body: dict) -> dict:
    url  = f"{BASE_URL}{path}"
    resp = client.post(url, headers=_auth_headers("POST", f"/trade-api/v2{path}"),
                       json=body, timeout=15.0)
    if not resp.is_success:
        raise httpx.HTTPStatusError(
            f"{resp.status_code} {resp.text}", request=resp.request, response=resp
        )
    return resp.json()


# ── Kalshi API Calls ──────────────────────────────────────────────────────────
def get_open_positions(client: httpx.Client) -> list[dict]:
    data = _get(client, "/portfolio/positions")
    return [p for p in data.get("market_positions", []) if (p.get("position") or 0) > 0]


def get_market_prices(client: httpx.Client, ticker: str) -> tuple[int | None, int | None]:
    """
    Returns (last_price, yes_bid) in whole cents, or (None, None).
    yes_bid is used as the probability reference and also as the sell order floor.
    """
    try:
        market  = _get(client, f"/markets/{ticker}").get("market", {})
        last_p  = market.get("last_price")
        bid_p   = market.get("yes_bid")
        yes_bid = int(bid_p)  if bid_p  and int(bid_p)  > 0 else None
        last    = int(last_p) if last_p and int(last_p) > 0 else yes_bid
        return last, yes_bid
    except Exception as e:
        log.warning(f"    Could not read market data for {ticker}: {e}")
        return None, None


def sell_position(client: httpx.Client, ticker: str, count: int, yes_price: int) -> dict:
    """Market sell. yes_price (current bid) required by Kalshi even on market orders."""
    return _post(client, "/portfolio/orders", {
        "action": "sell",
        "type": "market",
        "ticker": ticker,
        "count": count,
        "side": "yes",
        "yes_price": max(1, yes_price),
        "client_order_id": str(uuid.uuid4()),
    })


# ── State Persistence (SQLite) ────────────────────────────────────────────────
def _init_db():
    Path("data").mkdir(exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        # exit_watch: tracks when each position's probability first fell below threshold
        conn.execute("""
            CREATE TABLE IF NOT EXISTS exit_watch (
                ticker                TEXT PRIMARY KEY,
                below_threshold_since TEXT NOT NULL,
                updated_at            TEXT NOT NULL
            )
        """)
        # bot_settings: key-value store (used by dashboard to pause/resume the bot)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS bot_settings (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        # Default to disabled on first run — enable via the dashboard
        conn.execute(
            "INSERT OR IGNORE INTO bot_settings (key, value) VALUES ('bot_enabled', 'false')"
        )
        conn.commit()


def _is_bot_enabled() -> bool:
    """Check the bot_enabled flag in SQLite. Returns True if the bot should scan."""
    try:
        with sqlite3.connect(DB_PATH) as conn:
            row = conn.execute(
                "SELECT value FROM bot_settings WHERE key='bot_enabled'"
            ).fetchone()
            return row is None or row[0] == "true"
    except Exception:
        return True  # default to enabled on DB error


def _load_watch(ticker: str) -> dict | None:
    """Return the exit_watch row for this ticker, or None if not present."""
    try:
        with sqlite3.connect(DB_PATH) as conn:
            row = conn.execute(
                "SELECT below_threshold_since FROM exit_watch WHERE ticker=?",
                (ticker,),
            ).fetchone()
            return {"below_threshold_since": row[0]} if row else None
    except Exception as e:
        log.warning(f"    _load_watch error for {ticker}: {e}")
        return None


def _save_watch(ticker: str, since: str):
    """Record (or update) the timestamp when this ticker first fell below threshold."""
    now = datetime.datetime.utcnow().isoformat()
    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO exit_watch (ticker, below_threshold_since, updated_at) "
                "VALUES (?, ?, ?)",
                (ticker, since, now),
            )
    except Exception as e:
        log.warning(f"    _save_watch error for {ticker}: {e}")


def _clear_watch(ticker: str):
    """Remove the exit_watch entry for this ticker (timer reset or position exited)."""
    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("DELETE FROM exit_watch WHERE ticker=?", (ticker,))
    except Exception as e:
        log.warning(f"    _clear_watch error for {ticker}: {e}")


# ── Exit Logic ────────────────────────────────────────────────────────────────
def _check_low_odds_exit(
    client: httpx.Client, ticker: str, count: int, yes_bid: int | None
):
    """
    Core exit rule:
      - If yes_bid ≤ EXIT_THRESHOLD for ≥ EXIT_DURATION seconds → sell ALL.
      - If yes_bid recovers above EXIT_THRESHOLD → reset the timer.

    yes_bid (in cents) is the market's current implied probability.
    35¢ = 35% probability — completely independent of the entry price.
    """
    if yes_bid is None:
        log.warning(f"    [{ticker}] No bid available — skipping.")
        return

    log.info(f"    [{ticker}]  {count} contract(s)  probability={yes_bid}¢  threshold={EXIT_THRESHOLD}¢")

    if yes_bid <= EXIT_THRESHOLD:
        row = _load_watch(ticker)
        if row is None:
            # First time falling below threshold — start the timer
            since = datetime.datetime.utcnow().isoformat()
            _save_watch(ticker, since)
            log.info(
                f"    [{ticker}] Probability {yes_bid}¢ ≤ {EXIT_THRESHOLD}% — "
                f"timer started. Will sell in {EXIT_DURATION}s if it stays here."
            )
        else:
            since_dt = datetime.datetime.fromisoformat(row["below_threshold_since"])
            elapsed  = (datetime.datetime.utcnow() - since_dt).total_seconds()
            remaining = EXIT_DURATION - elapsed

            if elapsed >= EXIT_DURATION:
                log.info(
                    f"    [{ticker}] Probability has been ≤{EXIT_THRESHOLD}% "
                    f"for {elapsed:.0f}s (≥{EXIT_DURATION}s) — EXITING."
                )
                if DRY_RUN:
                    log.info(
                        f"    [DRY RUN] Would sell {count} contract(s) at ~{yes_bid}¢"
                    )
                elif EXECUTE_TRADES:
                    try:
                        result = sell_position(client, ticker, count, yes_bid)
                        log.info(f"    SOLD {count}x {ticker} at ~{yes_bid}¢ — {result}")
                    except Exception as e:
                        log.error(f"    SELL FAILED for {ticker}: {e}")
                        return  # Don't clear watch — retry next scan
                else:
                    log.info(
                        f"    [DISABLED] Would sell {count} contract(s) at ~{yes_bid}¢"
                    )
                _clear_watch(ticker)
            else:
                log.info(
                    f"    [{ticker}] Probability {yes_bid}¢ — "
                    f"{elapsed:.0f}s below threshold (selling in {remaining:.0f}s)."
                )
    else:
        # Probability recovered — reset the timer if one was running
        row = _load_watch(ticker)
        if row is not None:
            since_dt = datetime.datetime.fromisoformat(row["below_threshold_since"])
            elapsed  = (datetime.datetime.utcnow() - since_dt).total_seconds()
            log.info(
                f"    [{ticker}] Probability recovered to {yes_bid}¢ "
                f"(was below {EXIT_THRESHOLD}% for {elapsed:.0f}s) — timer reset."
            )
            _clear_watch(ticker)
        else:
            log.info(f"    [{ticker}] Holding — probability {yes_bid}¢ > {EXIT_THRESHOLD}%.")


# ── Main Scan Logic ───────────────────────────────────────────────────────────
def run_scan(client: httpx.Client):
    """
    One full scan cycle:
    1. Fetch all open YES positions from Kalshi.
    2. For each: read yes_bid (current implied probability).
    3. Delegate to _check_low_odds_exit() which handles the timer logic.
    """
    try:
        positions = get_open_positions(client)
    except Exception as e:
        log.error(f"Failed to fetch positions: {e}")
        return

    if not positions:
        log.info("No open YES positions found.")
        return

    log.info(f"Found {len(positions)} open position(s).")

    for pos in positions:
        ticker = pos.get("ticker", "")
        count  = pos.get("position", 0)
        _, yes_bid = get_market_prices(client, ticker)
        _check_low_odds_exit(client, ticker, count, yes_bid)


# ── Entry Point ───────────────────────────────────────────────────────────────
def main():
    if not API_KEY or not API_SECRET:
        log.error("KALSHI_API_KEY and KALSHI_API_SECRET must be set in your environment.")
        sys.exit(1)

    _init_db()

    mode = "DRY RUN (no real orders)" if DRY_RUN else "LIVE (real orders will be placed)"

    log.info("=" * 72)
    log.info("  Kalshi Auto-Exit Bot — Low-Odds Stop Loss")
    log.info(f"  Mode          : {mode}")
    log.info(f"  Poll interval : {POLL_INTERVAL}s")
    log.info(f"  Execute Trades: {'ENABLED' if EXECUTE_TRADES else 'DISABLED (trades logged only)'}")
    log.info(f"  Exit rule     : sell ALL if probability ≤ {EXIT_THRESHOLD}% for ≥ {EXIT_DURATION}s")
    log.info("=" * 72)

    if DRY_RUN:
        log.info("  Set DRY_RUN=false in .env when ready to go live.")
        log.info("=" * 72)

    with httpx.Client() as client:
        while True:
            if _is_bot_enabled():
                now = datetime.datetime.now().strftime("%H:%M:%S")
                log.info(f"─── Scan @ {now} " + "─" * 47)
                run_scan(client)
                log.info(f"Sleeping {POLL_INTERVAL}s...\n")
            else:
                log.info("Bot is PAUSED — toggle via the dashboard to resume.")
            time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
