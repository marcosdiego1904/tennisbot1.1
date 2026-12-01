"""Alertas Telegram: formato (puro, spec 8.4) y envío con dedupe por alert_log (RF-11; ACL-24; RNF-08)."""
from __future__ import annotations

import hashlib
import logging
import sys
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

import httpx

from parlaypro.db import Database
from parlaypro.ledger import pick_label
from parlaypro.models import Alert, LegEval, Stake
from parlaypro.timeutil import fmt_kickoff, fmt_take, utcnow

log = logging.getLogger(__name__)

REASON_TEXT = {
    "match_dudoso": "emparejado dudoso", "stale": "cuota Pinnacle sin actualizar (stale)",
    "overround_alto": "margen de Pinnacle anormalmente alto", "edge_sospechoso": "edge > +10, probable error de datos",
    "counts_extra_time": "el contrato cuenta prórroga o penaltis", "fee_desconocido": "comisión de la serie desconocida",
    "lambda_sin_solucion": "no se pudo calcular λ", "pausa": "pausa activa, revisar registro",
    "sin_bankroll": "fija el bankroll con /bankroll <usd>", "tope_diario": "tope diario",
    "tope_partido": "tope por partido (3 %)", "max_piernas": "máx. 2 piernas por partido",
    "stake_minimo": "stake por debajo del mínimo", "scanner_parado": "escáner parado por la revisión de 200 apuestas",
}


def _c(v) -> str:
    return "—" if v is None else f"{v:g}¢"


def _num_es(v: float) -> str:
    return f"{int(round(v)):,}".replace(",", ".")


def _pct1(p: float) -> str:
    return f"{100 * p:.1f} %"


def _pct_stake(pct: float) -> str:
    s = f"{pct:.2f}".rstrip("0").rstrip(".")
    return f"{s} %"


def _usd(v: float) -> str:
    return f"${v:,.0f}" if abs(v - round(v)) < 0.005 else f"${v:,.2f}"


def _adj(a: float) -> str:
    return "0" if not a else f"{a:+g}"


@dataclass
class LegView:
    cand_id: int
    pick: str
    home: str
    away: str
    league_label: str
    kickoff: datetime
    fair_taken_at: datetime | None
    leg: LegEval
    stake: Stake
    contracts: int
    flags: list[str] = field(default_factory=list)
    is_knockout: bool = False
    depth_cut: bool = False
    tz: str = "America/New_York"

    @property
    def title(self) -> str:
        label = pick_label(self.pick, self.home, self.away)
        if self.leg.route == "draw_plus_opp":
            opp = self.away if self.pick == "no_home" else self.home
            return f"{label} (Sí empate + Sí {opp})"
        if self.pick in ("no_home", "no_away"):
            team = self.home if self.pick == "no_home" else self.away
            return f"{label} (No en ¿Ganará {team}?)"
        line = {"u25": "2.5", "u35": "3.5", "u45": "4.5"}[self.pick]
        return f"{label} (No en ¿Más de {line} goles?)"

    @property
    def match_line(self) -> str:
        return f"{self.home}–{self.away} · {self.league_label} · {fmt_kickoff(self.kickoff, self.tz)}"


def _route_name(route: str, pick: str, home: str, away: str) -> str:
    if route == "direct_no":
        return "No directo"
    return f"empate+{away if pick == 'no_home' else home}"


def _kalshi_lines(v: LegView) -> list[str]:
    out = []
    for lg in v.leg.chosen.legs:
        b = lg.book
        side = "No" if lg.side == "no" else f"Sí {lg.label}"      # label: "empate" o el nombre del rival
        out.append(f"Kalshi {side}: bid {_c(b.bid_c)} / ask {_c(b.ask_c)} · spread {_c(b.spread_c)} · "
                   f"vol 24 h {_num_es(b.volume_24h)}")
    return out


def format_apostar(v: LegView) -> str:
    lg = v.leg
    lines = [f"🎯 APOSTAR — {v.title}", v.match_line]
    if v.is_knockout:
        lines.append("⚠️ Revisar si el mercado cuenta la prórroga")
    take = f", toma {fmt_take(v.fair_taken_at, v.tz)}" if v.fair_taken_at else ""
    lines.append(f"Precio justo: {_pct1(lg.p_fair)} (Pinnacle de-vig{take})")
    lines.append(f"Ajuste: {_adj(lg.adjust_pts)} · Prob final: {_pct1(lg.p_final)}")
    lines += _kalshi_lines(v)
    chosen = f"Ruta: {_route_name(lg.route, v.pick, v.home, v.away)} ({lg.chosen.ask_cost_c:.1f}¢ al ask)"
    if lg.alternative is not None:
        alt = lg.alternative
        chosen += f" más barata que {_route_name(alt.route, v.pick, v.home, v.away)} ({alt.ask_cost_c:.1f}¢)"
    lines.append(chosen)
    edge = lg.edge_limit if lg.order_type == "limite" else lg.edge_taker
    if lg.order_type == "limite":
        prices = lg.chosen.limit_prices_c
        price_txt = f"{lg.limit_price_c}¢" if len(prices) == 1 else " + ".join(f"{p}¢" for p in prices)
        lines.append(f"Orden: LÍMITE a {price_txt} · edge neto {edge:+.1f}")
    else:
        lines.append(f"Orden: MERCADO a {lg.exec_price_c}¢ · edge neto {edge:+.1f}")
    if len(lg.chosen.legs) == 1:
        lines.append(f"No pagar más de: {_c(lg.max_price_limit_c)} con límite / {_c(lg.max_price_taker_c)} "
                     f"cruzando el spread")
    else:
        lines.append("No pagar más de: los precios indicados en cada pata")
    lines.append(f"Stake: {_pct_stake(v.stake.pct)} = {_usd(v.stake.usd)} → {v.contracts} contratos")
    if v.depth_cut and lg.order_type == "mercado" and lg.max_price_taker_c is not None:
        lines.append(f"Compra {v.contracts} a {lg.exec_price_c}¢; no subas a {lg.max_price_taker_c + 1}¢")
    lines.append(f"Flags: {', '.join(v.flags) if v.flags else 'ninguno'}")
    price = lg.exec_price_c
    lines.append(f"/apostado {v.cand_id} {v.contracts} {price}   /descartar {v.cand_id}")
    return "\n".join(lines)


def format_vigilar(v: LegView, reasons: tuple[str, ...]) -> str:
    lg = v.leg
    lines = [f"👀 VIGILAR — {v.title}", v.match_line]
    edges = f"edge al ask {lg.edge_taker:+.1f}" if lg.edge_taker is not None else ""
    if lg.edge_limit is not None and lg.chosen.limit_prices_c:
        edges += f" · con límite a {sum(lg.chosen.limit_prices_c)}¢ {lg.edge_limit:+.1f}"
    lines.append(f"Precio justo: {_pct1(lg.p_fair)} · Prob final: {_pct1(lg.p_final)} · {edges}")
    motivo = ", ".join(REASON_TEXT.get(r, r) for r in reasons) if reasons else \
        "edge entre −1 y +2: se revisa en cada toma y en la ventana de alineaciones"
    lines.append(f"Motivo: {motivo}")
    lines.append(f"/descartar {v.cand_id} <motivo>")
    return "\n".join(lines)


def format_revisar_leg(v: LegView, reasons: tuple[str, ...]) -> str:
    lg = v.leg
    best = lg.best_edge if lg.best_edge is not None else 0.0
    return "\n".join([
        f"⚠️ REVISAR — {v.title}", v.match_line,
        f"Edge calculado {best:+.1f}, pero no se recomienda apostar: "
        + ", ".join(REASON_TEXT.get(r, r) for r in reasons),
        f"/descartar {v.cand_id} <motivo>",
    ])


def format_revisar_match(home: str, away: str, league_label: str, kickoff: datetime, problem: str,
                         suggestions: tuple[str, ...], tz: str) -> str:
    lines = [f"⚠️ REVISAR — emparejado Kalshi ↔ The Odds API",
             f"{home}–{away} · {league_label} · {fmt_kickoff(kickoff, tz)}", problem,
             "Sin alerta de apuesta para este partido hasta resolverlo."]
    lines += list(suggestions)
    return "\n".join(lines)


def format_reminder(home: str, away: str, league_label: str, kickoff: datetime, legs: list[str], tz: str) -> str:
    out = [f"⏰ RECORDATORIO — Salen alineaciones de {home}–{away} ({league_label}, {fmt_kickoff(kickoff, tz)}); "
           "revisa bajas y rotación."]
    if legs:
        out.append("Piernas abiertas: " + "; ".join(legs))
    out.append("Si hay una noticia: /ajuste <id> <±puntos> <motivo>  ·  /sinconfirmar <id>")
    return "\n".join(out)


def format_pause(balance: float, peak: float, dd: float) -> str:
    return (f"⛔ PAUSA — caída del {100 * dd:.1f} % desde el máximo ({_usd(peak)} → {_usd(balance)}). "
            "Pausa activa, revisar registro. Las piernas con edge saldrán como VIGILAR con stake 0. "
            "Reactiva con /bankroll <usd>.")


def alert_hash(alert: Alert) -> str:
    return hashlib.sha256(f"{alert.type}|{alert.key}".encode()).hexdigest()


# --- Envío ---------------------------------------------------------------------------------------

class Telegram:
    def __init__(self, token: str, chat_id: str, transport: httpx.AsyncBaseTransport | None = None):
        self.base = f"https://api.telegram.org/bot{token}"
        self.chat_id = str(chat_id)
        self._client = httpx.AsyncClient(timeout=40, transport=transport)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def send(self, text: str) -> None:
        resp = await self._client.post(f"{self.base}/sendMessage",
                                       json={"chat_id": self.chat_id, "text": text, "disable_web_page_preview": True})
        if resp.status_code >= 400:
            raise RuntimeError(f"Telegram HTTP {resp.status_code}")

    async def updates(self, offset: int | None, timeout: int) -> list[dict]:
        params = {"timeout": timeout, "allowed_updates": '["message"]'}
        if offset is not None:
            params["offset"] = offset
        resp = await self._client.get(f"{self.base}/getUpdates", params=params, timeout=timeout + 10)
        if resp.status_code >= 400:
            raise RuntimeError(f"Telegram HTTP {resp.status_code}")
        return resp.json().get("result", [])


class Notifier:
    """Envía alertas una sola vez por (tipo, contenido relevante). Sin Telegram, escribe en stdout."""

    def __init__(self, db: Database, telegram: Telegram | None, clock: Callable[[], datetime] = utcnow,
                 out=None):
        self.db, self.telegram, self.clock = db, telegram, clock
        self.out = out
        self.sent: list[Alert] = []

    async def _deliver(self, text: str) -> None:
        if self.telegram is None:
            print(f"\n----- TELEGRAM -----\n{text}\n--------------------", file=self.out or sys.stdout, flush=True)
            return
        await self.telegram.send(text)

    async def send(self, alert: Alert) -> bool:
        h = alert_hash(alert)
        if not self.db.claim_alert(alert.type, h, alert.candidate_id, self.clock()):
            return False
        try:
            await self._deliver(alert.text)
        except Exception:
            self.db.release_alert(alert.type, h)
            log.exception("fallo al enviar alerta %s", alert.type)
            return False
        self.sent.append(alert)
        return True

    async def say(self, text: str) -> None:
        """Respuesta directa a un comando (sin dedupe)."""
        try:
            await self._deliver(text)
        except Exception:
            log.exception("fallo al responder por Telegram")
