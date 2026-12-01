"""Tres simulaciones del bot completo con reloj simulado y datos INVENTADOS (no son cuotas reales).

Usa el código de producción (planificador, evaluador, alertas, comandos, BD en memoria) con clientes falsos de
Kalshi y The Odds API. Imprime una línea de tiempo con lo que Marcos vería en Telegram.

    python scripts/simular.py            # las tres
    python scripts/simular.py 2          # solo la segunda
"""
import asyncio
import io
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from parlaypro.__main__ import seed_aliases  # noqa: E402
from parlaypro.app import Runner  # noqa: E402
from parlaypro.commands import Commands  # noqa: E402
from parlaypro.config import load_config  # noqa: E402
from parlaypro.db import Database  # noqa: E402
from parlaypro.ledger import ensure_initial_bankroll  # noqa: E402
from parlaypro.models import OddsEvent  # noqa: E402
from parlaypro.notifier import Notifier  # noqa: E402
from parlaypro.timeutil import to_et  # noqa: E402
from tests.fakes import FakeClock, FakeKalshi, FakeOdds, market  # noqa: E402

UTC = timezone.utc
_DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def hora(dt):
    d = to_et(dt)
    return f"{_DIAS[d.weekday()]} {d.day} dic {d:%H:%M} ET"


class Sim:
    def __init__(self, titulo, events):
        print("\n" + "═" * 78 + f"\n{titulo}\n" + "═" * 78)
        self.clock = FakeClock(datetime(2026, 12, 1, tzinfo=UTC))
        self.cfg = load_config()
        self.db = Database(":memory:")
        seed_aliases(self.db)
        self.kalshi = FakeKalshi(self.clock)
        self.odds = FakeOdds(self.clock, events)
        self.odds.remaining = 412
        self.notifier = Notifier(self.db, None, self.clock, out=io.StringIO())
        self.runner = Runner(self.cfg, self.db, self.kalshi, self.odds, self.notifier, self.clock)
        self.cmd = Commands(self.db, self.cfg, self.clock, reevaluate=self.runner.reevaluate_fixture,
                            rematch=self.runner.rematch_all, send_alert=self.notifier.send)
        self._seen = 0

    def _flush(self):
        for a in self.notifier.sent[self._seen:]:
            print(f"\n┌─ [{hora(self.clock())}] 📱 Telegram · {a.type}")
            for line in a.text.splitlines():
                print(f"│ {line}")
            print("└" + "─" * 60)
        self._seen = len(self.notifier.sent)

    def nota(self, texto):
        print(f"\n   ({hora(self.clock())}) {texto}")

    def hasta(self, end, step_min=1):
        """Avanza el reloj ejecutando el tick del planificador, como en producción."""
        while self.clock() < end:
            asyncio.run(self.runner.tick())
            self._flush()
            self.clock.set(self.clock() + timedelta(minutes=step_min))
        self.clock.set(end)

    def marcos(self, texto):
        print(f"\n   🧑 Marcos escribe: {texto}")
        reply = asyncio.run(self.cmd.handle(texto))
        self._flush()
        print("   🤖 Bot responde: " + reply.replace("\n", "\n                   "))

    def ultimo_id(self, tipo="APOSTAR"):
        return [a for a in self.notifier.sent if a.type == tipo][-1].candidate_id


def iso(dt):
    return dt.isoformat().replace("+00:00", "Z")


# ─────────────────────────────────────────────────────────────────────────────────────────────────
def sim1():
    k = datetime(2026, 12, 5, 12, 30, tzinfo=UTC)                     # sáb 5 dic 07:30 ET
    s = Sim("SIMULACIÓN 1 · Partido normal: Chelsea–Liverpool (Premier). Edge el día antes, orden límite, "
            "apuesta registrada y cierre", [OddsEvent("e1", "soccer_epl", k, "Chelsea", "Liverpool")])
    E, T, close = "KXEPLGAME-26DEC05CFCLFC", "KXEPLTOTAL-26DEC05CFCLFC", iso(k + timedelta(hours=48))

    def kalshi(cfc_yes_bid, cfc_yes_ask):
        s.kalshi.game = [market(f"{E}-CFC", E, cfc_yes_bid, cfc_yes_ask, sub="Chelsea", close=close, vol=18400),
                         market(f"{E}-LFC", E, 46, 48, sub="Liverpool", close=close),
                         market(f"{E}-TIE", E, 21, 23, sub="Tie", close=close)]
        s.kalshi.total = [market(f"{T}-3", T, 52, 53, floor=2.5, close=close),
                          market(f"{T}-4", T, 28, 31, floor=3.5, close=close),
                          market(f"{T}-5", T, 13, 15, floor=4.5, close=close)]

    kalshi(30, 34)
    s.odds.prices["e1"] = {"h2h": (3.55, 3.95, 2.05), "totals": (2.5, 1.83, 2.07)}
    s.clock.set(datetime(2026, 12, 4, 18, 20, tzinfo=UTC))           # vie 13:20 ET
    ensure_initial_bankroll(s.db, s.cfg.risk.initial_bankroll_usd, s.clock(), s.cfg.timezone_display)
    s.nota("Bankroll $500. El bot está corriendo; a las 13:30 toca la toma 'día antes' (T−18 h).")
    s.hasta(datetime(2026, 12, 4, 18, 40, tzinfo=UTC))
    s.nota("Marcos pone en Kalshi una orden límite: No de Chelsea a 67¢ × 11. Se ejecuta por la noche.")
    s.marcos(f"/apostado {s.ultimo_id()} 11 67 limite")
    s.clock.set(datetime(2026, 12, 4, 18, 45, tzinfo=UTC))
    s.nota("…la tarde y la noche pasan sin alertas (nada cambió); solo llega el resumen diario de las 21:00.")
    s.hasta(datetime(2026, 12, 5, 11, 0, tzinfo=UTC), step_min=15)
    s.nota("Sábado: salen las alineaciones. Pinnacle mueve Chelsea a 3.70 / 3.95 / 1.98; Kalshi No sube a 72¢.")
    s.odds.prices["e1"]["h2h"] = (3.70, 3.95, 1.98)
    kalshi(28, 32)
    s.hasta(datetime(2026, 12, 5, 11, 20, tzinfo=UTC))
    s.marcos("/hoy")
    s.hasta(datetime(2026, 12, 5, 12, 25, tzinfo=UTC))
    s.nota("T−10: la pierna Under 3.5 que estaba en vigilancia caduca; ya no habrá más alertas de este partido.")
    print(f"\n   Estado final de las piernas: " + ", ".join(
        f"{r['pick']}={r['state']}" for r in s.db.q("SELECT pick, state FROM candidate ORDER BY id")))
    print(f"   Créditos usados: {412 - s.odds.remaining} (día antes 2 + alineaciones 2×2)")


# ─────────────────────────────────────────────────────────────────────────────────────────────────
def sim2():
    k = datetime(2026, 12, 6, 16, 30, tzinfo=UTC)                     # dom 6 dic 11:30 ET
    s = Sim("SIMULACIÓN 2 · Ventana de alineaciones: Tottenham–Arsenal. Pinnacle reacciona a la alineación y "
            "Kalshi no → orden a mercado", [OddsEvent("e2", "soccer_epl", k, "Tottenham Hotspur", "Arsenal")])
    E, close = "KXEPLGAME-26DEC06TOTARS", iso(k + timedelta(hours=48))

    def kalshi(ars_yes_bid, ars_yes_ask, size):
        s.kalshi.game = [market(f"{E}-TOT", E, 24, 25, sub="Tottenham", close=close),
                         market(f"{E}-ARS", E, ars_yes_bid, ars_yes_ask, sub="Arsenal", close=close,
                                yes_bid_size=size, vol=9200),
                         market(f"{E}-TIE", E, 26, 27, sub="Tie", close=close)]

    kalshi(50, 52, 3)                                                  # No de Arsenal: bid 48 / ask 50 (3 contratos)
    s.kalshi.books[f"{E}-ARS"] = ([(49, 120), (50, 3)], [(48, 300)])   # detrás del 50¢ hay 120 a 51¢
    s.odds.prices["e2"] = {"h2h": (3.90, 3.70, 1.98)}
    s.clock.set(datetime(2026, 12, 5, 22, 20, tzinfo=UTC))           # sáb 17:20 ET
    ensure_initial_bankroll(s.db, s.cfg.risk.initial_bankroll_usd, s.clock(), s.cfg.timezone_display)
    s.nota("Sábado. Toma 'día antes' a las 17:30 ET (T−18 h): Arsenal a 1.98 → 'Arsenal no gana' 51.0 %.")
    s.hasta(datetime(2026, 12, 5, 22, 45, tzinfo=UTC))
    s.nota("Sin edge suficiente: queda en vigilancia. Domingo, el bot se despierta para la ventana de alineaciones.")
    s.hasta(datetime(2026, 12, 6, 15, 12, tzinfo=UTC), step_min=15)
    s.nota("10:13 ET: salen las alineaciones (Arsenal sin su delantero titular). Pinnacle pasa a 3.60 / 3.60 / 2.12; "
           "Kalshi sigue en 48 / 50.")
    s.odds.prices["e2"] = {"h2h": (3.60, 3.60, 2.12)}
    s.hasta(datetime(2026, 12, 6, 15, 20, tzinfo=UTC))
    s.nota("Marcos compra a mercado los 3 contratos que hay a 50¢ y no sube a 51¢.")
    s.marcos(f"/apostado {s.ultimo_id()} 3 50 mercado")
    s.nota("10:28 ET: Kalshi por fin reacciona (No ask 53¢). La pierna ya está apostada: no hay más mensajes.")
    kalshi(47, 49, 50)
    s.hasta(datetime(2026, 12, 6, 16, 25, tzinfo=UTC))
    print(f"\n   Estado final: " + ", ".join(
        f"{r['pick']}={r['state']}" for r in s.db.q("SELECT pick, state FROM candidate ORDER BY id")))
    print(f"   Lecturas del libro Kalshi en la ventana: {s.kalshi.orderbook_calls} de profundidad + sondeo cada 90 s")


# ─────────────────────────────────────────────────────────────────────────────────────────────────
def sim3():
    k = datetime(2026, 12, 5, 14, 30, tzinfo=UTC)                     # sáb 5 dic 09:30 ET
    s = Sim("SIMULACIÓN 3 · Un día con problemas: Dortmund–Schalke (Bundesliga). Emparejado dudoso, /alias, "
            "datos sin confirmar, ajuste manual y pausa por bankroll",
            [OddsEvent("e3", "soccer_germany_bundesliga", k, "Borussia Dortmund", "FC Schalke 04")])
    E, T, close = "KXBUNDESLIGAGAME-26DEC05BVBSCH", "KXBUNDESLIGATOTAL-26DEC05BVBSCH", iso(k + timedelta(hours=48))
    s.kalshi.game = [market(f"{E}-BVB", E, 60, 62, sub="Dortmund", close=close),
                     market(f"{E}-SCH", E, 14, 15, sub="Schalke", close=close),
                     market(f"{E}-TIE", E, 20, 22, sub="Tie", close=close)]
    s.kalshi.total = [market(f"{T}-4", T, 34, 37, floor=3.5, close=close, vol=6100),   # No 63 / 66
                      market(f"{T}-5", T, 11, 12, floor=4.5, close=close)]              # No 88 / 89
    s.odds.prices["e3"] = {"h2h": (1.45, 4.80, 6.50), "totals": (2.75, 1.98, 1.92)}    # línea asiática 2.75
    s.db.run("DELETE FROM team_alias WHERE league='bundesliga' AND canonical_name='Borussia Dortmund'")
    s.clock.set(datetime(2026, 12, 4, 20, 20, tzinfo=UTC))           # vie 15:20 ET
    ensure_initial_bankroll(s.db, s.cfg.risk.initial_bankroll_usd, s.clock(), s.cfg.timezone_display)
    s.nota("Simulamos que falta el alias de Dortmund (Kalshi lo llama 'Dortmund', The Odds API 'Borussia Dortmund').")
    s.hasta(datetime(2026, 12, 4, 20, 40, tzinfo=UTC))
    s.nota("Marcos copia el comando sugerido.")
    s.marcos("/alias Dortmund = Borussia Dortmund")
    s.nota("Marcos lee que el central titular de Dortmund es duda.")
    s.marcos(f"/sinconfirmar {s.ultimo_id()}")
    s.nota("Luego confirma una baja ofensiva de Dortmund que Pinnacle aún no refleja: sube el under 2 puntos.")
    s.marcos(f"/ajuste {s.ultimo_id()} +2 baja de Adeyemi confirmada")
    s.nota("Un rumor sin fuente le tienta a subir 6 puntos a 'Schalke no gana'; el bot no lo permite.")
    sch = s.db.one("SELECT id FROM candidate WHERE pick='no_away'")["id"]
    s.marcos(f"/ajuste {sch} +6 rumor en redes")
    s.hasta(datetime(2026, 12, 4, 20, 45, tzinfo=UTC))
    s.hasta(datetime(2026, 12, 5, 0, 45, tzinfo=UTC), step_min=15)
    s.nota("Esa noche Marcos actualiza su balance tras una mala jornada de otras apuestas.")
    s.marcos("/bankroll 390")
    s.hasta(datetime(2026, 12, 5, 13, 0, tzinfo=UTC), step_min=15)
    s.nota("Sábado, ventana de alineaciones: llega toma Pinnacle nueva (el ajuste deja de aplicarse) y el bankroll "
           "sigue en pausa, así que la pierna baja a VIGILAR con stake 0.")
    s.hasta(datetime(2026, 12, 5, 14, 25, tzinfo=UTC))
    print(f"\n   Estado final: " + ", ".join(
        f"{r['pick']}={r['state']}" for r in s.db.q("SELECT pick, state FROM candidate ORDER BY id")))


if __name__ == "__main__":
    which = sys.argv[1:] or ["1", "2", "3"]
    for w in which:
        {"1": sim1, "2": sim2, "3": sim3}[w]()
