"""Arranque de ParlayPro: `python -m parlaypro [--dry-run] [--no-odds] [--once]` (RNF-10).

Un solo proceso: planificador (tick cada 60 s) + lectura de Telegram (long polling) + /health en $PORT.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import logging
import os
import signal
from pathlib import Path

from parlaypro import __version__
from parlaypro.app import Runner
from parlaypro.commands import Commands
from parlaypro.config import ROOT, load_config
from parlaypro.db import Database
from parlaypro.kalshi_client import KalshiClient
from parlaypro.ledger import ensure_initial_bankroll
from parlaypro.notifier import Notifier, Telegram
from parlaypro.odds_client import OddsClient
from parlaypro.timeutil import utcnow

log = logging.getLogger("parlaypro")
ALIASES_CSV = ROOT / "data" / "aliases.csv"


def seed_aliases(db: Database, path: Path = ALIASES_CSV) -> int:
    """Carga data/aliases.csv (idempotente: INSERT OR IGNORE)."""
    if not path.exists():
        return 0
    n = 0
    with path.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            n += db.add_alias(r["canonical_name"], r["league"], r["source"], r["alias_kind"], r["alias"])
    return n


async def health_server(port: int, state: dict):
    async def handle(reader, writer):
        try:
            await reader.read(1024)
            body = json.dumps(state, default=str).encode()
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
                         + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n" + body)
            await writer.drain()
        finally:
            writer.close()
    server = await asyncio.start_server(handle, "0.0.0.0", port)
    log.info("health en :%s", port)
    return server


async def telegram_loop(tg: Telegram, commands: Commands, notifier: Notifier, chat_id: str, timeout: int,
                        stop: asyncio.Event):
    offset = None
    while not stop.is_set():
        try:
            updates = await tg.updates(offset, timeout)
        except Exception as exc:
            log.warning("Telegram getUpdates: %s", exc)
            await asyncio.sleep(5)
            continue
        for u in updates:
            offset = u["update_id"] + 1
            msg = u.get("message") or {}
            if str((msg.get("chat") or {}).get("id")) != str(chat_id):     # RNF-08: solo el chat de Marcos
                continue
            text = msg.get("text") or ""
            try:
                reply = await commands.handle(text)
            except Exception as exc:
                log.exception("comando %r", text)
                reply = f"Error procesando el comando: {type(exc).__name__}"
            await notifier.say(reply)


async def main_async(args) -> None:
    cfg = load_config()
    db = Database()
    db.reset_running_jobs()
    n = seed_aliases(db)
    ensure_initial_bankroll(db, cfg.risk.initial_bankroll_usd, utcnow(), cfg.timezone_display)
    log.info("ParlayPro %s · BD %s · alias nuevos %s", __version__, db.path, n)

    kalshi = KalshiClient(os.getenv("KALSHI_BASE_URL") or cfg.kalshi.base_url,
                          api_key=os.getenv("KALSHI_API_KEY"), api_secret=os.getenv("KALSHI_API_SECRET"),
                          timeout=cfg.kalshi.timeout_s, retries=cfg.kalshi.retries)
    odds = OddsClient(cfg.oddsapi.base_url, os.getenv("ODDS_API_KEY"), regions=cfg.oddsapi.regions,
                      bookmaker=cfg.oddsapi.bookmaker, timeout=cfg.oddsapi.timeout_s, retries=cfg.oddsapi.retries)
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    tg = Telegram(token, chat) if (token and chat and not args.dry_run) else None
    notifier = Notifier(db, tg)
    runner = Runner(cfg, db, kalshi, odds, notifier, no_odds=args.no_odds)
    commands = Commands(db, cfg, utcnow, reevaluate=runner.reevaluate_fixture, rematch=runner.rematch_all,
                        send_alert=notifier.send)

    if not odds.configured:
        log.warning("Falta ODDS_API_KEY: solo se leerá Kalshi; no habrá precio justo ni alertas de apuesta.")
    if tg is None:
        log.warning("Sin TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID (o --dry-run): las alertas se escriben en el log.")

    state = {"service": "parlaypro", "version": __version__, "started": utcnow(), "last_tick": None,
             "odds_api": odds.configured, "telegram": tg is not None}
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass

    server = None
    if os.getenv("PORT") and not args.once:
        server = await health_server(int(os.environ["PORT"]), state)
    tasks = []
    if tg is not None and not args.once:
        await notifier.say(f"🤖 ParlayPro {__version__} arrancado. Odds API: {'sí' if odds.configured else 'NO'}. "
                           "/ayuda para los comandos.")
        tasks.append(asyncio.create_task(telegram_loop(tg, commands, notifier, chat, cfg.app.telegram_poll_timeout_s,
                                                       stop)))
    try:
        while not stop.is_set():
            ran = await runner.tick()
            state["last_tick"] = utcnow()
            if ran:
                log.info("tick: %s", ", ".join(j.key for j in ran))
            if args.once:
                break
            try:
                await asyncio.wait_for(stop.wait(), timeout=cfg.app.tick_seconds)
            except asyncio.TimeoutError:
                pass
    finally:
        stop.set()
        for t in tasks:
            t.cancel()
        if server:
            server.close()
        await kalshi.aclose()
        await odds.aclose()
        if tg:
            await tg.aclose()
        db.close()


def main() -> None:
    ap = argparse.ArgumentParser(prog="parlaypro")
    ap.add_argument("--dry-run", action="store_true", help="no envía a Telegram: las alertas van al log")
    ap.add_argument("--no-odds", action="store_true", help="no llama a /odds (no gasta créditos)")
    ap.add_argument("--once", action="store_true", help="un solo tick y salir")
    args = ap.parse_args()
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)       # no loguear URLs con apiKey
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
