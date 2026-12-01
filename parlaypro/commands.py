"""Comandos de Telegram (spec 8.5, RF-14). Parseo puro + acciones sobre la BD."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Awaitable, Callable

from parlaypro.db import Database
from parlaypro.edge import apply_adjustment, fee_model_for
from parlaypro.ledger import (bankroll_latest, exposure, pick_label, record_bet, set_bankroll, week_bankroll)
from parlaypro.models import Alert, FeeModel
from parlaypro.notifier import format_pause
from parlaypro.timeutil import et_date, fmt_kickoff, iso, parse_iso

HELP = """Comandos:
/apostado <id> <contratos> <precio> [limite|mercado] — registra lo ejecutado
/ajuste <id> <±puntos> <motivo> — ajuste manual (máx. ±5)
/sinconfirmar <id> — datos importantes sin confirmar → stake × 0.5
/descartar <id> <motivo> — descarta la pierna
/alias <nombre_kalshi> = <nombre The Odds API> — añade un alias y reintenta el emparejado
/bankroll <usd> — fija el balance (reactiva si había pausa)
/hoy — candidatos, apuestas abiertas y exposición de hoy
/creditos — créditos restantes de The Odds API
/ayuda — esta lista"""

NUM = r"[+-−]?\d+(?:[.,]\d+)?"


@dataclass(frozen=True, slots=True)
class Command:
    name: str
    args: tuple


def _num(s: str) -> float:
    return float(s.replace(",", ".").replace("−", "-"))


def parse(text: str) -> Command | str:
    """Devuelve el comando o un texto de error para Marcos."""
    t = text.strip()
    if not t.startswith("/"):
        return "No entiendo el mensaje. /ayuda para ver los comandos."
    head, _, rest = t.partition(" ")
    name = head[1:].split("@")[0].lower()
    rest = rest.strip()
    if name == "apostado":
        m = re.fullmatch(rf"(\d+)\s+({NUM})\s+({NUM})(?:\s+(limite|límite|mercado))?", rest, re.IGNORECASE)
        if not m:
            return "Formato: /apostado <id> <contratos> <precio> [limite|mercado]"
        kind = (m.group(4) or "").lower().replace("í", "i") or None
        return Command("apostado", (int(m.group(1)), _num(m.group(2)), _num(m.group(3)), kind))
    if name == "ajuste":
        m = re.fullmatch(rf"(\d+)\s+({NUM})(?:\s+(.+))?", rest, re.DOTALL)
        if not m:
            return "Formato: /ajuste <id> <±puntos> <motivo>"
        return Command("ajuste", (int(m.group(1)), _num(m.group(2)), (m.group(3) or "").strip()))
    if name in ("sinconfirmar", "descartar"):
        m = re.fullmatch(r"(\d+)(?:\s+(.+))?", rest, re.DOTALL)
        if not m:
            return f"Formato: /{name} <id>" + (" <motivo>" if name == "descartar" else "")
        return Command(name, (int(m.group(1)), (m.group(2) or "").strip()))
    if name == "alias":
        if "=" not in rest:
            return "Formato: /alias <nombre_kalshi> = <nombre The Odds API>"
        a, b = (x.strip() for x in rest.split("=", 1))
        if not a or not b:
            return "Formato: /alias <nombre_kalshi> = <nombre The Odds API>"
        return Command("alias", (a, b))
    if name == "bankroll":
        m = re.fullmatch(r"\$?(\d+(?:[.,]\d+)?)", rest)
        if not m:
            return "Formato: /bankroll <usd>"
        return Command("bankroll", (_num(m.group(1)),))
    if name in ("hoy", "creditos", "créditos", "ayuda", "start", "help"):
        return Command({"créditos": "creditos", "start": "ayuda", "help": "ayuda"}.get(name, name), ())
    return f"Comando desconocido /{name}. /ayuda para ver los comandos."


class Commands:
    def __init__(self, db: Database, cfg, clock: Callable[[], datetime],
                 reevaluate: Callable[[int], Awaitable[None]] | None = None,
                 rematch: Callable[[], Awaitable[None]] | None = None,
                 send_alert: Callable[[Alert], Awaitable[bool]] | None = None):
        self.db, self.cfg, self.clock = db, cfg, clock
        self.reevaluate, self.rematch, self.send_alert = reevaluate, rematch, send_alert
        self.tz = cfg.timezone_display

    async def handle(self, text: str) -> str:
        cmd = parse(text)
        if isinstance(cmd, str):
            return cmd
        return await getattr(self, f"_{cmd.name}")(*cmd.args)

    def _cand(self, cid: int):
        return self.db.candidate(cid)

    def _fees_for(self, cand) -> FeeModel:
        markets = self.db.markets_for_fixture(cand["fixture_id"])
        kind = {"no_home": "win_home", "no_away": "win_away", "u25": "over_2.5", "u35": "over_3.5",
                "u45": "over_4.5"}[cand["pick"]]
        if cand["route"] == "draw_plus_opp":
            kind = "draw"
        m = markets.get(kind)
        fm = fee_model_for(m["fee_type"], m["fee_multiplier"], self.cfg.fees) if m else None
        return fm or FeeModel()

    async def _apostado(self, cid, contracts, price, kind):
        cand = self._cand(cid)
        if cand is None:
            return f"No existe la pierna {cid}."
        if contracts <= 0 or not 0 < price < 100 * (2 if cand["route"] == "draw_plus_opp" else 1):
            return "Contratos o precio no válidos (precio en centavos, p. ej. 67)."
        kind = kind or (cand["order_type"] if cand["order_type"] in ("limite", "mercado") else "limite")
        now = self.clock()
        bank = week_bankroll(self.db, now, self.tz)
        res = record_bet(self.db, cid, contracts, price, kind, self._fees_for(cand), bank, now)
        fx = self.db.fixture(cand["fixture_id"])
        fix, day, _ = exposure(self.db, fx["id"], parse_iso(fx["kickoff_utc"]), self.tz)
        warn = ""
        if cand["max_price_taker_c"] and kind == "mercado" and price > cand["max_price_taker_c"]:
            warn = f"\n⚠️ Pagaste más que el tope ({cand['max_price_taker_c']}¢)."
        return (f"✅ Apuesta {res['id']} registrada: {pick_label(cand['pick'], fx['home'], fx['away'])} · "
                f"{contracts:g} × {price:g}¢ ({'límite' if kind == 'limite' else 'mercado'}), comisión "
                f"${res['fee']:.2f}, stake {res['stake_pct']:.2f} %.\nExposición: partido {fix:.2f} % · día {day:.2f} %"
                + warn)

    async def _ajuste(self, cid, pts, reason):
        cand = self._cand(cid)
        if cand is None:
            return f"No existe la pierna {cid}."
        ok, why = apply_adjustment(pts, reason, self.cfg.edge.max_adjust_pts)
        now = self.clock()
        if not ok and why == "falta el motivo":
            return "El ajuste necesita un motivo: /ajuste <id> <±puntos> <motivo>"
        self.db.run("INSERT INTO adjustment(candidate_id, created_at, pts, reason, accepted) VALUES(?,?,?,?,?)",
                    (cid, iso(now), pts, reason, int(ok)))
        if not ok:
            self.db.update_candidate(cid, state="descartado", manual_final=1, discard_reason="el mercado sabe algo",
                                     updated_at=iso(now))
            return f"❌ Pierna {cid} descartada: un ajuste de {pts:+g} supera ±{self.cfg.edge.max_adjust_pts:g} " \
                   "(el mercado sabe algo)."
        self.db.update_candidate(cid, adjust_pts=pts, adjust_reason=reason, adjust_at=iso(now), updated_at=iso(now))
        if self.reevaluate:
            await self.reevaluate(cand["fixture_id"])
        return f"✅ Ajuste {pts:+g} guardado en la pierna {cid} ({reason}). Recalculada con los últimos precios."

    async def _sinconfirmar(self, cid, _reason):
        cand = self._cand(cid)
        if cand is None:
            return f"No existe la pierna {cid}."
        self.db.update_candidate(cid, sin_confirmar=1, updated_at=iso(self.clock()))
        if self.reevaluate:
            await self.reevaluate(cand["fixture_id"])
        return f"✅ Pierna {cid} marcada sin confirmar: stake × 0.5."

    async def _descartar(self, cid, reason):
        cand = self._cand(cid)
        if cand is None:
            return f"No existe la pierna {cid}."
        if cand["state"] == "apostado":
            return f"La pierna {cid} ya está apostada; no se puede descartar."
        self.db.update_candidate(cid, state="descartado", manual_final=1, discard_reason=reason or "manual",
                                 updated_at=iso(self.clock()))
        return f"🗑️ Pierna {cid} descartada{': ' + reason if reason else ''}."

    async def _alias(self, kalshi_name, canonical):
        leagues = {r["league"] for r in self.db.q("SELECT league FROM team_alias WHERE canonical_name=?", (canonical,))}
        leagues |= {r["league"] for r in self.db.q(
            "SELECT league FROM fixture WHERE oddsapi_home=? OR oddsapi_away=?", (canonical, canonical))}
        if not leagues:
            return f"No conozco el equipo '{canonical}' en The Odds API. Copia el nombre exacto de la alerta REVISAR."
        for lg in sorted(leagues):
            self.db.add_alias(canonical, lg, "kalshi", "name", kalshi_name)
            self.db.add_alias(canonical, lg, "oddsapi", "name", canonical)
        if self.rematch:
            await self.rematch()
        return f"✅ Alias guardado: {kalshi_name} = {canonical} ({', '.join(sorted(leagues))}). Emparejado reintentado."

    async def _bankroll(self, usd):
        now = self.clock()
        res = set_bankroll(self.db, usd, now, self.tz, self.cfg.risk.pause_drawdown)
        if res["entered_pause"] and self.send_alert:
            await self.send_alert(Alert("PAUSA", format_pause(usd, res["peak"], res["drawdown"]),
                                        f"pause|{et_date(now, self.tz)}|{usd}"))
        msg = f"✅ Bankroll ${usd:,.2f} · máximo ${res['peak']:,.2f} · caída {100 * res['drawdown']:.1f} %"
        if res["resumed"]:
            msg += "\n▶️ Pausa levantada."
        elif res["paused"]:
            msg += "\n⛔ Pausa activa."
        return msg + "\n(Los stakes de esta semana usan el balance del lunes.)"

    async def _hoy(self):
        now = self.clock()
        today = et_date(now, self.tz)
        rows = self.db.q("SELECT c.*, f.home, f.away, f.kickoff_utc FROM candidate c JOIN fixture f "
                         "ON f.id = c.fixture_id WHERE c.state IN ('alertado','vigilancia','apostado') "
                         "AND f.kickoff_utc > ? ORDER BY f.kickoff_utc", (iso(now - timedelta(hours=3)),))
        rows = [r for r in rows if et_date(parse_iso(r["kickoff_utc"]), self.tz) == today]
        lines = [f"📋 Hoy {today:%d/%m}"]
        if not rows:
            lines.append("Sin candidatos para hoy.")
        for r in rows:
            edge = max(e for e in (r["edge_taker"], r["edge_limit"], -99) if e is not None)
            lines.append(f"[{r['id']}] {r['state']} · {pick_label(r['pick'], r['home'], r['away'])} · "
                         f"{fmt_kickoff(parse_iso(r['kickoff_utc']), self.tz)} · edge {edge:+.1f}")
        bets = self.db.q("SELECT b.*, f.kickoff_utc FROM bet b JOIN candidate c ON c.id=b.candidate_id "
                         "JOIN fixture f ON f.id=c.fixture_id WHERE b.result IS NULL")
        day_pct = sum(b["stake_pct"] for b in bets if et_date(parse_iso(b["kickoff_utc"]), self.tz) == today)
        lines.append(f"Apuestas abiertas: {len(bets)} · exposición de hoy {day_pct:.2f} % / "
                     f"{self.cfg.risk.max_day_pct:g} %")
        b = bankroll_latest(self.db)
        if b:
            lines.append(f"Bankroll ${b['balance_usd']:,.2f}{' · ⛔ pausa' if b['paused'] else ''}")
        return "\n".join(lines)

    async def _creditos(self):
        rem = self.db.get_setting("credits_remaining")
        return f"Créditos de The Odds API restantes: {rem}" if rem else "Aún no hay datos de créditos."

    async def _ayuda(self):
        return HELP
