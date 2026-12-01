"""Ciclo de evaluación de un partido (spec 8.3): precio justo → rutas → edge → orden → stake → estado → alerta.

Cada evaluación de una pierna deja una fila inmutable en candidate_eval con los ids de las tomas (RNF-06).
"""
from __future__ import annotations

import json
import logging
import math
from dataclasses import replace
from datetime import datetime, timedelta

from parlaypro.db import Database
from parlaypro.edge import EdgeParams, evaluate_leg, fee_model_for
from parlaypro.ledger import exposure, is_paused, week_bankroll
from parlaypro.matcher import acceptable
from parlaypro.models import PICKS, Alert, KalshiQuote, LegEval, PrevContext, RouteLeg, Stake
from parlaypro.notifier import LegView, format_apostar, format_revisar_leg, format_vigilar
from parlaypro.risk import RiskParams, low_volume, size
from parlaypro.state import transition
from parlaypro.timeutil import iso, parse_iso

log = logging.getLogger(__name__)

UNDER_KIND = {"u25": "over_2.5", "u35": "over_3.5", "u45": "over_4.5"}


class Evaluator:
    def __init__(self, db: Database, cfg):
        self.db, self.cfg = db, cfg
        self.tz = cfg.timezone_display
        self.ep = EdgeParams.from_config(cfg)
        self.rp = RiskParams.from_config(cfg)

    # --- helpers ---------------------------------------------------------------------------------
    def _fresh_quote(self, ticker: str, now: datetime) -> KalshiQuote | None:
        q = self.db.latest_quote(ticker)
        if q is None or now - q.taken_at > timedelta(minutes=self.cfg.kalshi.max_quote_age_min):
            return None                     # RNF-05: no se rellena con una toma vieja
        return q

    def _is_stale(self, fair) -> bool:
        taken, last = parse_iso(fair["taken_at"]), parse_iso(fair["pinnacle_last_update"])
        if last is None:
            return True
        limit = self.cfg.freshness.max_lag_lineup_min if fair["take_kind"] == "alineaciones" \
            else self.cfg.freshness.max_lag_min
        return (taken - last) > timedelta(minutes=limit)

    def _routes(self, pick: str, markets: dict, quotes: dict, fees: dict, home: str, away: str):
        def L(kind: str, side: str, label: str):
            m = markets.get(kind)
            if m is None or quotes.get(m["ticker"]) is None or fees.get(m["ticker"]) is None:
                return None
            return RouteLeg(m["ticker"], side, label, quotes[m["ticker"]].side_book(side), fees[m["ticker"]])

        routes = {}
        if pick in ("no_home", "no_away"):
            mine, opp = ("win_home", "win_away") if pick == "no_home" else ("win_away", "win_home")
            opp_name = away if pick == "no_home" else home
            a = L(mine, "no", "No")
            if a:
                routes["direct_no"] = [a]
            d, o = L("draw", "yes", "empate"), L(opp, "yes", opp_name)
            if d and o:
                routes["draw_plus_opp"] = [d, o]
        else:
            a = L(UNDER_KIND[pick], "no", "No")
            if a:
                routes["direct_no"] = [a]
        return routes

    # --- principal -------------------------------------------------------------------------------
    def evaluate_fixture(self, fixture_id: int, fair_id: int, now: datetime, *, in_window: bool) -> list[Alert]:
        db, cfg = self.db, self.cfg
        fx = db.fixture(fixture_id)
        link = db.link(fixture_id)
        if fx is None or link is None or not acceptable(link["confidence"], link["kickoff_diff_min"],
                                                        bool(link["confirmed_by_user"]),
                                                        cfg.matching.max_kickoff_diff_min):
            return []                        # la alerta REVISAR del emparejado la manda el runner (8.3.1)
        fair = db.one("SELECT * FROM fair_price WHERE id=?", (fair_id,))
        if fair is None:
            return []
        kickoff = parse_iso(fx["kickoff_utc"])
        minutes = (kickoff - now).total_seconds() / 60.0
        markets = db.markets_for_fixture(fixture_id)
        quotes = {m["ticker"]: self._fresh_quote(m["ticker"], now) for m in markets.values()}
        fees = {m["ticker"]: fee_model_for(m["fee_type"], m["fee_multiplier"], cfg.fees) for m in markets.values()}
        fair_flags = json.loads(fair["flags"] or "[]")
        stale = self._is_stale(fair)
        yes_asks = [quotes[markets[k]["ticker"]].yes_ask if k in markets and quotes.get(markets[k]["ticker"]) else None
                    for k in ("win_home", "win_away", "draw")]
        yes_sum = sum(yes_asks) if all(a is not None for a in yes_asks) else None
        league_label = getattr(cfg.leagues, fx["league"]).label
        bank = week_bankroll(db, now, self.tz)
        paused = is_paused(db)
        review_mult = float(db.get_setting("review_multiplier", "1.0"))
        scanner_stopped = db.get_setting("scanner_stopped", "0") == "1"
        fair_last = parse_iso(fair["pinnacle_last_update"])

        alerts: list[Alert] = []
        for pick in PICKS:
            p_fair = fair[f"p_{pick}"]
            if p_fair is None:
                continue
            routes = self._routes(pick, markets, quotes, fees, fx["home"], fx["away"])
            if not routes:
                continue                     # principio 3: sin precio ejecutable no hay pierna
            cand = db.ensure_candidate(fixture_id, pick, now)
            if cand["state"] in ("apostado", "caducado") or (cand["state"] == "descartado" and cand["manual_final"]):
                continue

            # Ajuste manual vigente (7.6, ACL-23)
            adjust = cand["adjust_pts"] or 0.0
            if adjust and cand["adjust_at"] and fair_last and fair_last > parse_iso(cand["adjust_at"]):
                db.update_candidate(cand["id"], adjust_pts=0, adjust_reason=None, adjust_at=None)
                db.run("UPDATE adjustment SET retired_at=? WHERE candidate_id=? AND retired_at IS NULL",
                       (iso(now), cand["id"]))
                alerts.append(Alert("INFO", f"ℹ️ Ajuste de la pierna {cand['id']} retirado: hay toma Pinnacle nueva "
                                            f"posterior al ajuste.", f"adj_retired|{cand['id']}|{fair_id}", cand["id"]))
                adjust = 0.0

            prev_row = db.prev_eval_other_fair(cand["id"], fair_id)
            prev = PrevContext(prev_row["p_fair"], prev_row["ask_c"]) if prev_row and prev_row["p_fair"] is not None \
                else None
            route_markets = [m for k, m in markets.items() if any(l.ticker == m["ticker"] for r in routes.values() for l in r)]
            base_flags = [f for f in fair_flags]
            if cand["sin_confirmar"]:
                base_flags.append("sin_confirmar")
            if stale:
                base_flags.append("stale")
            if fx["is_knockout"]:
                base_flags.append("prorroga")
            leg = evaluate_leg(pick, p_fair, adjust, routes, self.ep, minutes_to_kickoff=minutes,
                               in_lineup_window=in_window, prev=prev,
                               yes_ask_sum_1x2=yes_sum if pick in ("no_home", "no_away") else None,
                               base_flags=base_flags)
            if leg is None:
                continue
            leg = self._cap_to_alerted(leg, cand)

            # Stake (7.8)
            open_fix, open_day, legs_open = exposure(db, fixture_id, kickoff, self.tz, exclude_candidate=cand["id"])
            if leg.cost_c is not None:
                stake = size(leg.p_final, leg.cost_c, self.rp, bankroll_usd=bank, flags=leg.flags,
                             open_fixture_pct=open_fix, open_day_pct=open_day, legs_in_fixture=legs_open,
                             paused=paused, review_multiplier=review_mult)
            else:
                stake = Stake(0.0, 0.0, 0)
            contracts, depth_cut = stake.contracts, False
            flags = list(leg.flags)
            if leg.order_type == "mercado" and leg.contracts_available is not None and stake.contracts:
                avail = math.floor(leg.contracts_available + 1e-9)
                if avail < contracts:
                    contracts, depth_cut = avail, True
            top_size = leg.chosen.legs[0].book.ask_size if leg.chosen else 0.0
            if leg.order_type == "mercado" and low_volume(top_size, stake.contracts, self.rp.low_volume_ratio):
                flags.append("poco_volumen")

            blockers = set(stake.blockers)
            for f in ("stale", "overround_alto", "edge_sospechoso", "lambda_sin_solucion"):
                if f in flags:
                    blockers.add(f)
            if any(m["counts_extra_time"] for m in route_markets):
                blockers.add("counts_extra_time")
            if scanner_stopped:
                blockers.add("scanner_parado")
            if not blockers and leg.order_type != "ninguna" and contracts <= 0:
                blockers.add("stake_minimo")

            current = None if cand["state"] == "nuevo" else cand["state"]
            tr = transition(current, manual_final=bool(cand["manual_final"]), best_edge=leg.best_edge,
                            order_type=leg.order_type, blockers=blockers, minutes_to_kickoff=minutes,
                            min_edge=self.ep.min_edge_pts, watch_floor=cfg.edge.watch_floor_pts,
                            cutoff_min=self.ep.cutoff_min)

            quote_ids = [l.book.quote_id for l in leg.chosen.legs if l.book.quote_id is not None]
            ask_now = sum(l.book.ask_c for l in leg.chosen.legs)
            fields = dict(
                fair_price_id=fair_id, kalshi_quote_ids=quote_ids, route=leg.route, p_fair=leg.p_fair,
                p_final=leg.p_final, exec_price_c=leg.exec_price_c, fee_taker_c=leg.fee_taker_c,
                fee_maker_c=leg.fee_maker_c, edge_taker=leg.edge_taker, edge_limit=leg.edge_limit,
                order_type=leg.order_type, limit_price_c=leg.limit_price_c, max_price_taker_c=leg.max_price_taker_c,
                max_price_limit_c=leg.max_price_limit_c, stake_pct=stake.pct, stake_usd=stake.usd,
                contracts=contracts, flags=flags, state=tr.state, updated_at=iso(now),
            )
            view = LegView(cand["id"], pick, fx["home"], fx["away"], league_label, kickoff,
                           parse_iso(fair["taken_at"]), leg, stake, contracts, flags, bool(fx["is_knockout"]),
                           depth_cut, self.tz)
            if tr.alert == "APOSTAR":
                fields.update(alerted_max_taker_c=leg.max_price_taker_c, alerted_max_limit_c=leg.max_price_limit_c)
                key = f"{cand['id']}|{leg.route}|{leg.order_type}|{leg.exec_price_c}|{leg.max_price_taker_c}|" \
                      f"{leg.max_price_limit_c}|{contracts}"
                alert = Alert("APOSTAR", format_apostar(view), key, cand["id"])
                first = leg.chosen.legs[0]
                if depth_cut and len(leg.chosen.legs) == 1 and not first.book.ask_levels:
                    alert.extra["depth_ticker"] = first.ticker      # el runner pide /orderbook y recalcula
                alerts.append(alert)
            elif tr.alert == "VIGILAR":
                key = f"{cand['id']}|{','.join(tr.reasons) or 'edge'}"
                alerts.append(Alert("VIGILAR", format_vigilar(view, tr.reasons), key, cand["id"]))
            elif tr.alert == "REVISAR":
                key = f"{cand['id']}|{','.join(tr.reasons)}"
                alerts.append(Alert("REVISAR", format_revisar_leg(view, tr.reasons), key, cand["id"]))
            db.update_candidate(cand["id"], **fields)
            db.insert_eval(cand["id"], now, fair_id, quote_ids, ask_now, leg.p_fair, _payload(leg, stake, blockers),
                           tr.state)
        return alerts

    def _cap_to_alerted(self, leg: LegEval, cand) -> LegEval:
        """7.7.6: el "no pagar más de" de una pierna ya alertada nunca sube."""
        cap_t, cap_l = cand["alerted_max_taker_c"], cand["alerted_max_limit_c"]
        if cap_t is None and cap_l is None:
            return leg
        max_t = leg.max_price_taker_c if cap_t is None or leg.max_price_taker_c is None else min(cap_t, leg.max_price_taker_c)
        max_l = leg.max_price_limit_c if cap_l is None or leg.max_price_limit_c is None else min(cap_l, leg.max_price_limit_c)
        order = leg.order_type
        if order == "mercado" and max_t is not None and leg.exec_price_c is not None and leg.exec_price_c > max_t \
                and len(leg.chosen.legs) == 1:
            order = "ninguna"
        if order == "limite" and max_l is not None and leg.limit_price_c is not None and leg.limit_price_c > max_l \
                and len(leg.chosen.legs) == 1:
            order = "ninguna"
        return replace(leg, max_price_taker_c=max_t, max_price_limit_c=max_l, order_type=order)


def _payload(leg: LegEval, stake: Stake, blockers) -> dict:
    return {
        "pick": leg.pick, "route": leg.route, "p_fair": leg.p_fair, "adjust": leg.adjust_pts, "p_final": leg.p_final,
        "edge_taker": leg.edge_taker, "edge_limit": leg.edge_limit, "order": leg.order_type,
        "limit_price_c": leg.limit_price_c, "exec_price_c": leg.exec_price_c, "max_taker": leg.max_price_taker_c,
        "max_limit": leg.max_price_limit_c, "cost_c": leg.cost_c, "flags": list(leg.flags),
        "stake_pct": stake.pct, "stake_usd": stake.usd, "contracts": stake.contracts,
        "stake_reasons": list(stake.reasons), "blockers": sorted(blockers),
        "legs": [{"ticker": l.ticker, "side": l.side, "bid": l.book.bid_c, "ask": l.book.ask_c,
                  "ask_size": l.book.ask_size} for l in leg.chosen.legs],
    }
