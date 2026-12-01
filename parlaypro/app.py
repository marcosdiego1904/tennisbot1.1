"""Orquestación: ejecuta los trabajos del planificador contra los clientes, la BD y el notifier."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Callable

from parlaypro.db import Database
from parlaypro.evaluator import Evaluator
from parlaypro.kalshi_client import KalshiClient, quote_with_depth
from parlaypro.ledger import daily_bankroll_row, pick_label
from parlaypro.matcher import AliasBook, acceptable, link_event
from parlaypro.models import Alert, KalshiEvent
from parlaypro.notifier import Notifier, alert_hash, format_reminder, format_revisar_match
from parlaypro.odds_client import OddsClient
from parlaypro.pricing import compute_fair
from parlaypro.scheduler import ODDS_KINDS, FixtureInfo, Job, budget_allows, plan_jobs
from parlaypro.timeutil import et_date, iso, parse_iso, utcnow

log = logging.getLogger(__name__)

ACTIVE_STATES = ("vigilancia", "alertado", "nuevo", "descartado")


class Runner:
    def __init__(self, cfg, db: Database, kalshi: KalshiClient, odds: OddsClient, notifier: Notifier,
                 clock: Callable[[], datetime] = utcnow, *, no_odds: bool = False):
        self.cfg, self.db, self.kalshi, self.odds, self.notifier, self.clock = cfg, db, kalshi, odds, notifier, clock
        self.no_odds = no_odds
        self.evaluator = Evaluator(db, cfg)
        self.tz = cfg.timezone_display
        self.leagues = list(cfg.leagues.keys())
        self._kalshi_events: dict[str, list[KalshiEvent]] = {}

    # --- tick ------------------------------------------------------------------------------------
    def _fixture_infos(self, now: datetime) -> list[FixtureInfo]:
        rows = self.db.upcoming_fixtures(now - timedelta(hours=4), now + timedelta(days=self.cfg.app.horizon_days))
        return [FixtureInfo(r["id"], r["league"], parse_iso(r["kickoff_utc"])) for r in rows]

    def _ids_in_states(self, states) -> set[int]:
        return {r["fixture_id"] for r in self.db.candidates_in_states(states)}

    async def tick(self) -> list[Job]:
        now = self.clock()
        jobs = plan_jobs(now, self._fixture_infos(now), self._ids_in_states(("vigilancia", "alertado")),
                         self._ids_in_states(("vigilancia", "alertado")), self.cfg, leagues=self.leagues)
        ran = []
        for job in jobs:
            if self.db.job_done(job.key):
                continue
            self.db.job_start(job.key, job.kind, job.due, now)
            try:
                status = await getattr(self, f"job_{job.kind}")(job) or "done"
                self.db.job_finish(job.key, self.clock(), status)
            except Exception as exc:          # una toma fallida no tumba el proceso (10.2)
                log.exception("trabajo %s falló", job.key)
                self.db.job_finish(job.key, self.clock(), "failed", f"{type(exc).__name__}: {exc}")
                await self.notifier.send(Alert(
                    "FALLO_TOMA", f"🛠️ Fallo de toma ({job.kind}{' · ' + job.league if job.league else ''}): "
                                  f"{type(exc).__name__}: {str(exc)[:200]}\nRevisa a mano si había algo abierto.",
                    job.key))
            ran.append(job)
        return ran

    # --- trabajos --------------------------------------------------------------------------------
    async def job_calendar(self, job: Job):
        for lg in self.leagues:
            try:
                await self.refresh_league(lg)
            except Exception:
                log.exception("calendario de %s falló", lg)
                raise

    async def job_bankroll(self, job: Job):
        daily_bankroll_row(self.db, self.clock(), self.tz)

    async def job_sweep(self, job: Job):
        return await self.take(job.league, "barrido")

    async def job_dayb(self, job: Job):
        return await self.take(job.league, "dia_antes")

    async def job_lineup(self, job: Job):
        return await self.take(job.league, "alineaciones")

    async def job_kpoll(self, job: Job):
        """Libro Kalshi cada 90 s en la ventana; recalcula con el precio justo de la misma ventana (ACL-20)."""
        fid = job.fixture_ids[0]
        fx = self.db.fixture(fid)
        if not fx or not fx["kalshi_event_ticker"]:
            return "skipped"
        kickoff = parse_iso(fx["kickoff_utc"])
        window_start = kickoff - timedelta(minutes=self.cfg.schedule.lineup_window_start_min)
        fair = self.db.one("SELECT * FROM fair_price WHERE fixture_id=? AND take_kind='alineaciones' AND taken_at>=? "
                           "ORDER BY taken_at DESC, id DESC LIMIT 1", (fid, iso(window_start)))
        if fair is None:
            return "skipped"
        lg = getattr(self.cfg.leagues, fx["league"])
        markets = await self.kalshi.event_quotes(lg.kalshi_game_series, lg.kalshi_total_series,
                                                 fx["kalshi_event_ticker"])
        known = {m["ticker"] for m in self.db.markets_for_fixture(fid).values()}
        for m in markets:
            if m.ticker in known:
                self.db.insert_quote(m.quote)
        await self._evaluate_and_send(fid, fair["id"], self.clock())

    async def job_reminder(self, job: Job):
        fid = job.fixture_ids[0]
        fx = self.db.fixture(fid)
        legs = [f"[{c['id']}] {pick_label(c['pick'], fx['home'], fx['away'])} ({c['state']})"
                for c in self.db.q("SELECT * FROM candidate WHERE fixture_id=? AND state IN ('vigilancia','alertado')",
                                   (fid,))]
        text = format_reminder(fx["home"], fx["away"], getattr(self.cfg.leagues, fx["league"]).label,
                               parse_iso(fx["kickoff_utc"]), legs, self.tz)
        await self.notifier.send(Alert("RECORDATORIO", text, f"reminder|{fid}"))

    async def job_cutoff(self, job: Job):
        """RF-13: a T−10 las piernas en vigilancia o alertadas caducan."""
        now = self.clock()
        self.db.run("UPDATE candidate SET state='caducado', updated_at=? WHERE fixture_id=? "
                    "AND state IN ('vigilancia','alertado','nuevo')", (iso(now), job.fixture_ids[0]))

    async def job_summary(self, job: Job):
        now = self.clock()
        today = et_date(now, self.tz)
        unmatched = self.db.q("SELECT f.* FROM fixture f LEFT JOIN match_link m ON m.fixture_id=f.id "
                              "WHERE f.kickoff_utc > ? AND (m.confidence IS NULL OR m.confidence IN ('none','fuzzy')) "
                              "ORDER BY f.kickoff_utc", (iso(now),))
        cands = self.db.q("SELECT state, COUNT(*) n FROM candidate GROUP BY state")
        credits = self.db.get_setting("credits_remaining", "?")
        lines = [f"🗒️ Resumen {today:%d/%m}", f"Créditos The Odds API: {credits}",
                 "Piernas: " + (", ".join(f"{r['state']} {r['n']}" for r in cands) or "ninguna")]
        if unmatched:
            lines.append(f"Partidos sin pareja segura en Kalshi ({len(unmatched)}):")
            lines += [f"· {r['home']}–{r['away']} ({r['league']})" for r in unmatched[:15]]
        await self.notifier.send(Alert("RESUMEN_DIARIO", "\n".join(lines), f"summary|{today}"))

    # --- calendario + emparejado -----------------------------------------------------------------
    async def refresh_league(self, league: str) -> list[int]:
        """RF-01..03: calendario (0 créditos), mercados Kalshi, emparejado y cotizaciones. Devuelve fixtures enlazados."""
        lg = getattr(self.cfg.leagues, league)
        now = self.clock()
        kevents, problems = await self.kalshi.league_events(league, lg.kalshi_game_series, lg.kalshi_total_series,
                                                            self.cfg.matching.kalshi_kickoff_offset_h)
        for p in problems:
            log.warning("Kalshi: %s", p)
        self._kalshi_events[league] = kevents
        if not self.odds.configured:
            return []
        events = await self.odds.events(lg.oddsapi_key)
        fees = {s: await self.kalshi.series_fee(s, self.cfg.kalshi.fee_cache_hours)
                for s in (lg.kalshi_game_series, lg.kalshi_total_series)}
        return await self._link_and_store(league, events, kevents, fees, now)

    async def rematch_all(self) -> None:
        """Tras /alias: reintenta el emparejado y, si un partido queda enlazado y su última toma Pinnacle es
        reciente (≤ freshness.max_fair_age_rematch_min), lo evalúa ya en vez de esperar a la próxima toma (ACL-34)."""
        now = self.clock()
        for league in self.leagues:
            for fid in await self.refresh_league(league):
                fair = self.db.latest_fair(fid)
                if fair is None:
                    continue
                age = now - parse_iso(fair["taken_at"])
                if age <= timedelta(minutes=self.cfg.freshness.max_fair_age_rematch_min):
                    await self._evaluate_and_send(fid, fair["id"], now)

    async def _link_and_store(self, league, events, kevents, fees, now) -> list[int]:
        lg = getattr(self.cfg.leagues, league)
        book = AliasBook(self.db.aliases(), self.cfg.matching.strip_suffixes)
        horizon = now + timedelta(days=self.cfg.app.horizon_days)
        linked = []
        for ev in events:
            if not (now - timedelta(hours=3) < ev.commence_time <= horizon):
                continue
            knockout = bool(lg.knockout_from) and ev.commence_time.date().isoformat() >= lg.knockout_from
            fid = self.db.upsert_fixture(league=league, home=ev.home_team, away=ev.away_team, kickoff=ev.commence_time,
                                         oddsapi_event_id=ev.id, oddsapi_home=ev.home_team, oddsapi_away=ev.away_team,
                                         is_knockout=knockout)
            res = link_event(league, ev, kevents, book, max_diff_min=self.cfg.matching.max_kickoff_diff_min,
                             fuzzy_min=self.cfg.matching.fuzzy_min_ratio)
            suffix = res.kalshi.suffix if res.kalshi else None
            self.db.upsert_link(fid, res.confidence, res.kickoff_diff_min, res.problem, suffix)
            link = self.db.link(fid)
            ok = acceptable(link["confidence"], link["kickoff_diff_min"], bool(link["confirmed_by_user"]),
                            self.cfg.matching.max_kickoff_diff_min)
            if res.kalshi is None:
                continue                                    # sin_mercado_kalshi: va al resumen diario
            if not ok:
                await self.notifier.send(Alert(
                    "REVISAR", format_revisar_match(ev.home_team, ev.away_team, lg.label, ev.commence_time,
                                                    res.problem or "emparejado dudoso", res.suggestions, self.tz),
                    f"match|{fid}|{res.confidence}|{res.problem}|{suffix}"))
                continue
            self.db.set_fixture_kalshi(fid, suffix)
            for uuid, canonical in res.learned_uuids:
                self.db.add_alias(canonical, league, "kalshi", "uuid", uuid)
            for m in res.kalshi.markets.values():
                fee_type, mult = fees.get(m.series_ticker, (None, None))
                _, changed = self.db.upsert_market(fid, m, fee_type, mult, now)
                if changed:
                    await self.notifier.send(Alert("REVISAR", f"⚠️ REVISAR — cambió el texto de reglas de {m.ticker}. "
                                                              "Comprueba que sigue siendo 90 minutos.",
                                                   f"rules|{m.ticker}|{m.rules_text_hash}"))
                self.db.insert_quote(m.quote)
            linked.append(fid)
        return linked

    # --- tomas Pinnacle --------------------------------------------------------------------------
    async def take(self, league: str, take_kind: str) -> str:
        lg = getattr(self.cfg.leagues, league)
        await self.refresh_league(league)
        if self.no_odds or not self.odds.configured:
            return "skipped"
        remaining = self.db.get_setting("credits_remaining")
        remaining = int(remaining) if remaining is not None else None
        if not budget_allows(take_kind, remaining, self.cfg.budget.reserve_min_credits):
            log.info("presupuesto: se omite %s de %s (quedan %s)", take_kind, league, remaining)
            if remaining is not None and remaining <= 0:
                await self.notifier.send(Alert("SIN_CREDITOS", "⛽ Sin créditos de The Odds API: no se hacen más "
                                                               "tomas hasta que se renueve el mes.",
                                               f"nocredits|{et_date(self.clock(), self.tz):%Y-%m}"))
            return "skipped"
        _, snaps, remaining = await self.odds.odds(lg.oddsapi_key)
        if remaining is not None:
            self.db.set_setting("credits_remaining", remaining)
        now = self.clock()
        by_event: dict[str, dict] = {}
        for s in snaps:
            by_event.setdefault(s.event_id, {})[s.market] = s
        for event_id, mk in by_event.items():
            fx = self.db.fixture_by_event(event_id)
            if fx is None:
                continue                                    # se guardan las tomas aunque no haya pareja (ACL-34)
            kickoff = parse_iso(fx["kickoff_utc"])
            if kickoff <= now:
                continue
            h2h, tot = mk.get("h2h"), mk.get("totals")
            h2h_id = self.db.insert_snapshot(fx["id"], h2h, take_kind) if h2h else None
            tot_id = self.db.insert_snapshot(fx["id"], tot, take_kind) if tot else None
            p = self.cfg.pricing
            fp = compute_fair((h2h.price_home, h2h.price_draw, h2h.price_away) if h2h else None,
                              (tot.line, tot.price_over, tot.price_under) if tot else None,
                              overround_h2h_max=p.overround_h2h_max, lambda_lo=p.lambda_lo, lambda_hi=p.lambda_hi,
                              lambda_tol=p.lambda_tol)
            lasts = [s.pinnacle_last_update for s in (h2h, tot) if s is not None]
            last = None if any(x is None for x in lasts) else min(lasts)    # la más vieja manda (RNF-04)
            taken = min(s.taken_at for s in (h2h, tot) if s is not None)
            fair_id = self.db.insert_fair(fx["id"], fp, h2h_id, tot_id, take_kind, taken, last, now)
            if fx["kalshi_event_ticker"]:
                await self._evaluate_and_send(fx["id"], fair_id, now)
        return "done"

    def _in_window(self, fid: int, now: datetime) -> bool:
        fx = self.db.fixture(fid)
        k = parse_iso(fx["kickoff_utc"])
        return k - timedelta(minutes=self.cfg.schedule.lineup_window_start_min) <= now <= k

    async def _evaluate_and_send(self, fid: int, fair_id: int, now: datetime) -> None:
        in_window = self._in_window(fid, now)
        alerts = self.evaluator.evaluate_fixture(fid, fair_id, now, in_window=in_window)
        depth = [a.extra["depth_ticker"] for a in alerts if a.type == "APOSTAR" and a.extra.get("depth_ticker")
                 and not self.db.one("SELECT 1 FROM alert_log WHERE type=? AND message_hash=?",
                                     (a.type, alert_hash(a)))]       # alerta ya enviada: no hace falta el libro
        if depth:                                          # 7.3: precio ponderado para el tamaño
            for ticker in depth:
                base = self.db.latest_quote(ticker)
                yes, no = await self.kalshi.orderbook(ticker)
                self.db.insert_quote(quote_with_depth(base, yes, no, self.clock()))
            alerts = self.evaluator.evaluate_fixture(fid, fair_id, now, in_window=in_window)
        for a in alerts:
            await self.notifier.send(a)

    async def reevaluate_fixture(self, fid: int) -> None:
        """Tras /ajuste o /sinconfirmar: recalcula con la última toma Pinnacle y las cotizaciones vigentes."""
        fair = self.db.latest_fair(fid)
        if fair is None:
            return
        fx = self.db.fixture(fid)
        if fx and fx["kalshi_event_ticker"]:
            lg = getattr(self.cfg.leagues, fx["league"])
            try:
                markets = await self.kalshi.event_quotes(lg.kalshi_game_series, lg.kalshi_total_series,
                                                         fx["kalshi_event_ticker"])
                known = {m["ticker"] for m in self.db.markets_for_fixture(fid).values()}
                for m in markets:
                    if m.ticker in known:
                        self.db.insert_quote(m.quote)
            except Exception:
                log.exception("no se pudo refrescar Kalshi para %s", fid)
        await self._evaluate_and_send(fid, fair["id"], self.clock())


def odds_take_kind(job_kind: str) -> str:
    return ODDS_KINDS[job_kind]
