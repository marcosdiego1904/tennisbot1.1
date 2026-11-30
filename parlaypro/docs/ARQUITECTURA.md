# Arquitectura técnica

Diseño concreto de la sección 5 de la spec. Un proceso Python 3.12 asíncrono, una SQLite, un bot de Telegram.

## 1. Estructura de carpetas

```
parlaypro/
├── CLAUDE.md
├── SPIKE.md
├── pyproject.toml              # deps + [project.optional-dependencies] dev
├── config.example.toml         # todos los umbrales con los valores por defecto de la spec
├── .python-version             # 3.12 (Railway/nixpacks)
├── Procfile                    # worker: python -m parlaypro
├── data/.gitkeep               # la .db NO se versiona (añadir a .gitignore)
├── docs/                       # spec, aclaraciones, apis, esta guía, tests, plan, prompts
├── scripts/
│   ├── spike_kalshi.py         # lectura pública Kalshi → vuelca JSON a tests/fixtures/kalshi/
│   ├── spike_oddsapi.py        # GASTA créditos; exige --confirm → tests/fixtures/oddsapi/
│   ├── seed_aliases.py         # carga team_alias desde data/aliases.csv
│   └── export_csv.py           # RF-17 desde línea de comandos
├── data/aliases.csv            # canonical_name,league,source,alias_kind,alias
├── src/parlaypro/
│   ├── __main__.py             # arranque: config, BD, scheduler, bot
│   ├── config.py               # carga config.toml → dataclasses inmutables
│   ├── models.py               # dataclasses de dominio (ver §3)
│   ├── db.py                   # conexión, migraciones (schema.sql), repositorios
│   ├── schema.sql
│   ├── clock.py                # Clock real y FakeClock para tests
│   ├── timeutil.py             # UTC ↔ ET, formateo "sáb 5 dic 07:30 ET"
│   ├── odds_client.py
│   ├── kalshi_client.py
│   ├── matcher.py
│   ├── pricing.py              # PURO
│   ├── edge.py                 # PURO
│   ├── risk.py                 # PURO
│   ├── evaluator.py            # ciclo 8.3: orquesta pricing/edge/risk + estados + persistencia
│   ├── state.py                # máquina de estados (ACL-24), pura
│   ├── scheduler.py
│   ├── budget.py               # contador de créditos y política RNF-02
│   ├── notifier.py             # formateo de alertas (puro) + envío Telegram + dedupe
│   ├── commands.py             # /apostado, /ajuste, ... (parseo puro + acciones)
│   ├── ledger.py               # bets, bankroll, export CSV; fase 2: cierre, CLV, liquidación, revisiones
│   ├── dashboard.py            # fase 2 (FastAPI solo lectura)
│   └── executor.py             # fase 3
└── tests/
    ├── fixtures/{kalshi,oddsapi}/*.json
    ├── test_pricing.py  test_edge.py  test_risk.py  test_state.py
    ├── test_matcher.py  test_kalshi_client.py  test_odds_client.py
    ├── test_notifier.py  test_commands.py  test_ledger.py
    ├── test_scheduler.py  test_budget.py
    └── test_e2e_simulations.py   # casos 9.1–9.6 de punta a punta con FakeClock y clientes falsos
```

Dependencias: `httpx`, `apscheduler>=3.10,<4`, `python-telegram-bot>=21,<22`, `rapidfuzz`, `tzdata`.
Dev: `pytest`, `pytest-asyncio`, `respx` (mock de httpx). SQLite con `sqlite3` estándar envuelto en `asyncio.to_thread`
o `aiosqlite` (el repo ya lo usa). Configuración con `tomllib` (estándar).

## 2. Flujo

```
scheduler ──(trabajo: liga, tipo de toma)──► odds_client ──► odds_snapshot
     │                                     kalshi_client ──► kalshi_quote, kalshi_market
     ▼
 evaluator: por fixture con match_link aceptable
     pricing.fair_price(snapshot)      → fair_price
     edge.evaluate_leg(fair, quotes)   → LegEval (rutas, fees, edges, orden, no pagar más de)
     risk.size(leg, exposure, bank)    → Stake
     state.transition(candidate, eval) → nuevo estado + ¿alerta?
     persistir candidate, candidate_eval
     ▼
 notifier (dedupe por alert_log) ──► Telegram ──► Marcos ──► commands ──► ledger (bet, bankroll)
```

## 3. Tipos de dominio (`models.py`)

Todos `@dataclass(frozen=True, slots=True)`. Centavos `int`, probabilidades `float`, horas `datetime` UTC.

```python
League = Literal["epl", "laliga", "seriea", "bundesliga", "ligue1", "ucl"]
Pick   = Literal["no_home", "no_away", "u25", "u35", "u45"]
Route  = Literal["direct_no", "draw_plus_opp"]
State  = Literal["descartado", "vigilancia", "apostar", "alertado", "apostado", "caducado"]
OrderType = Literal["limite", "mercado", "ninguna"]
TakeKind  = Literal["barrido", "dia_antes", "alineaciones", "cierre", "manual"]

class OddsSnapshot:  id, fixture_id, taken_at, take_kind, pinnacle_last_update, market ("h2h"|"totals"), line,
                     price_home, price_draw, price_away, price_over, price_under, credits_remaining
class BookLevel:     price_c: int, qty: float
class KalshiQuote:   id, ticker, taken_at, yes_bid, no_bid, yes_ask, no_ask (int|None),
                     ask_size (float, del lado que se compra), volume_24h, last_price,
                     no_ask_levels: tuple[BookLevel,...], yes_ask_levels: tuple[BookLevel,...]  # vacío si solo top-of-book
class FeeModel:      taker_coef: float = 0.07, maker_coef: float = 0.0175
class FairPrice:     id, fixture_id, odds_snapshot_ids, p_home, p_draw, p_away, overround_h2h, overround_totals,
                     lam, main_line, p_u25, p_u35, p_u45, p_no_home, p_no_away, flags
class RouteCost:     route, legs: tuple[(ticker, price_c, fee_taker_c, fee_maker_c)], cost_taker_c: float, ...
class LegEval:       pick, route, p_fair, adjust_pts, p_final, exec_price_c, spread_c, fee_taker_c, fee_maker_c,
                     edge_taker, edge_limit|None, order_type, limit_price_c|None,
                     max_price_taker_c|None, max_price_limit_c|None, contracts_available_at_max, flags
class Stake:         pct, usd, contracts, reasons: tuple[str,...]
```

## 4. Funciones puras (contratos)

```python
# pricing.py — 7.1, 7.2
def devig(odds: Sequence[float]) -> tuple[list[float], float]           # (probs, overround)
def poisson_cdf(k: int, lam: float) -> float
def solve_lambda_half_line(line: float, p_under: float) -> float          # 1.5/2.5/3.5…; bisección [0.2, 6], tol 1e-6
def asian_under_implied(line: float, lam: float) -> float                 # ACL-12: W/(W+L)
def solve_lambda(line: float, p_under: float) -> float                    # despacha .5 / entera / cuarto
def unders_from_lambda(lam, main_line, p_under_main) -> dict[str, float]  # u25,u35,u45 (ACL-13)
def fair_price(h2h: OddsSnapshot|None, totals: OddsSnapshot|None, cfg) -> FairPrice

# edge.py — 7.3–7.5, 7.7
def fee_per_contract(price_c: int, coef: float) -> float                 # en centavos: coef*P*(1-P)*100
def order_fee_usd(contracts: float, price_c: int, coef: float) -> float  # ceil al centavo (7.4)
def walk_book(levels, contracts) -> float|None                            # precio medio ponderado (7.3)
def edge_pts(p_final, price_c, fee_c) -> float                            # 100*p_final - (price_c + fee_c)
def max_price(p_final, coef, min_edge) -> int|None                        # mayor entero con edge ≥ min_edge (7.7.5)
def evaluate_leg(pick, p_fair, adjust, quotes: dict[str, KalshiQuote], fees: dict[str, FeeModel],
                 prev: PrevContext|None, in_lineup_window: bool, minutes_to_kickoff: float, cfg) -> LegEval

# risk.py — 7.8
def kelly_fraction(p_final, cost_c) -> float                              # (p - c)/(1 - c)
def size(leg: LegEval, flags, bankroll_week_usd, open_fixture_pct, open_day_pct, legs_in_fixture,
         paused: bool, review_multiplier: float, cfg) -> Stake

# state.py — ACL-24
def transition(current: State|None, manual_final: bool, eval: LegEval, stake: Stake,
               minutes_to_kickoff: float, blockers: set[str], cfg) -> tuple[State, AlertType|None]
```

`blockers` = motivos que convierten APOSTAR en REVISAR/VIGILAR: `match_dudoso`, `stale`, `overround_alto`,
`edge_sospechoso`, `counts_extra_time`, `fee_desconocido`, `pausa`, `sin_bankroll`, `tope_diario`, `tope_partido`,
`max_piernas`, `scanner_parado` (revisión a 200).

## 5. Esquema SQLite (`schema.sql`)

Campos de la spec sección 6 + ACL-06/ACL-28. `PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;`

```sql
CREATE TABLE team_alias (
  id INTEGER PRIMARY KEY, canonical_name TEXT NOT NULL, league TEXT NOT NULL,
  source TEXT NOT NULL CHECK (source IN ('oddsapi','kalshi')),
  alias_kind TEXT NOT NULL DEFAULT 'name' CHECK (alias_kind IN ('name','code','uuid')),
  alias TEXT NOT NULL,                          -- normalizado (10.1.1) para 'name'
  UNIQUE (source, alias_kind, league, alias));
-- Nota: la spec dice único por (source, alias). Se añade league porque los códigos Kalshi se repiten entre ligas (ACL-06).

CREATE TABLE fixture (
  id INTEGER PRIMARY KEY, league TEXT NOT NULL, home TEXT NOT NULL, away TEXT NOT NULL,
  kickoff_utc TEXT NOT NULL, oddsapi_event_id TEXT UNIQUE, kalshi_event_ticker TEXT,  -- sufijo común, p. ej. 26DEC06TOTARS
  is_knockout INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'programado' CHECK (status IN ('programado','aplazado','jugado')));

CREATE TABLE match_link (
  fixture_id INTEGER PRIMARY KEY REFERENCES fixture(id),
  confidence TEXT NOT NULL CHECK (confidence IN ('exact','alias','fuzzy')),
  kickoff_diff_min REAL NOT NULL, confirmed_by_user INTEGER NOT NULL DEFAULT 0, details TEXT);

CREATE TABLE kalshi_market (
  ticker TEXT PRIMARY KEY, fixture_id INTEGER REFERENCES fixture(id), series_ticker TEXT NOT NULL,
  kind TEXT NOT NULL,                           -- win_home | win_away | draw | over_N (over_2.5 …)
  line REAL, rules_text_hash TEXT NOT NULL, counts_extra_time INTEGER NOT NULL,
  fee_type TEXT, fee_multiplier REAL, team_uuid TEXT, first_seen TEXT, last_seen TEXT);

CREATE TABLE odds_snapshot (
  id INTEGER PRIMARY KEY, fixture_id INTEGER NOT NULL REFERENCES fixture(id), taken_at TEXT NOT NULL,
  take_kind TEXT NOT NULL, pinnacle_last_update TEXT, market TEXT NOT NULL CHECK (market IN ('h2h','totals')),
  line REAL, price_home REAL, price_draw REAL, price_away REAL, price_over REAL, price_under REAL,
  credits_remaining INTEGER, raw_json TEXT);

CREATE TABLE kalshi_quote (
  id INTEGER PRIMARY KEY, ticker TEXT NOT NULL, taken_at TEXT NOT NULL,
  yes_bid INTEGER, no_bid INTEGER, yes_ask INTEGER, no_ask INTEGER,   -- centavos; no_ask = 100 − yes_bid
  yes_bid_size REAL, no_bid_size REAL, volume_24h REAL, last_price INTEGER,
  depth_json TEXT);                                                    -- niveles si se pidió /orderbook

CREATE TABLE fair_price (
  id INTEGER PRIMARY KEY, fixture_id INTEGER NOT NULL, h2h_snapshot_id INTEGER, totals_snapshot_id INTEGER,
  p_home REAL, p_draw REAL, p_away REAL, overround_h2h REAL, overround_totals REAL,
  lambda REAL, main_line REAL, p_u25 REAL, p_u35 REAL, p_u45 REAL, p_no_home REAL, p_no_away REAL,
  flags TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL);
-- La spec tiene un único odds_snapshot_id; h2h y totals son filas distintas en odds_snapshot, así que van dos.

CREATE TABLE candidate (                       -- una fila viva por (fixture, pick)
  id INTEGER PRIMARY KEY, fixture_id INTEGER NOT NULL, pick TEXT NOT NULL,
  fair_price_id INTEGER, kalshi_quote_ids TEXT, route TEXT, p_fair REAL,
  adjust_pts REAL NOT NULL DEFAULT 0, adjust_reason TEXT, adjust_at TEXT, p_final REAL,
  exec_price_c INTEGER, fee_taker_c REAL, fee_maker_c REAL, edge_taker REAL, edge_limit REAL,
  order_type TEXT, limit_price_c INTEGER, max_price_taker_c INTEGER, max_price_limit_c INTEGER,
  stake_pct REAL, stake_usd REAL, contracts INTEGER, flags TEXT NOT NULL DEFAULT '[]',
  state TEXT NOT NULL, manual_final INTEGER NOT NULL DEFAULT 0, discard_reason TEXT,
  sin_confirmar INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL,
  UNIQUE (fixture_id, pick));

CREATE TABLE candidate_eval (                  -- ACL-28: historial inmutable de cada evaluación
  id INTEGER PRIMARY KEY, candidate_id INTEGER NOT NULL, evaluated_at TEXT NOT NULL,
  fair_price_id INTEGER, kalshi_quote_ids TEXT NOT NULL, payload_json TEXT NOT NULL, state_after TEXT NOT NULL);

CREATE TABLE adjustment (
  id INTEGER PRIMARY KEY, candidate_id INTEGER NOT NULL, created_at TEXT NOT NULL,
  pts REAL NOT NULL, reason TEXT NOT NULL, accepted INTEGER NOT NULL, retired_at TEXT);

CREATE TABLE bet (
  id INTEGER PRIMARY KEY, candidate_id INTEGER NOT NULL, placed_at TEXT NOT NULL,
  contracts REAL NOT NULL, avg_price_c REAL NOT NULL, order_type TEXT NOT NULL, fee_paid_usd REAL NOT NULL,
  stake_pct REAL NOT NULL, closing_kalshi_c REAL, closing_kalshi_flag TEXT, closing_fair_p REAL,
  clv_kalshi_c REAL, clv_fair_pts REAL, result TEXT CHECK (result IN ('win','loss','void')), pnl_usd REAL,
  settled_at TEXT);

CREATE TABLE bankroll (
  date TEXT PRIMARY KEY, balance_usd REAL NOT NULL, peak_usd REAL NOT NULL,
  drawdown_pct REAL NOT NULL, paused INTEGER NOT NULL);

CREATE TABLE alert_log (
  id INTEGER PRIMARY KEY, candidate_id INTEGER, type TEXT NOT NULL, sent_at TEXT NOT NULL,
  message_hash TEXT NOT NULL, telegram_message_id INTEGER, UNIQUE (type, message_hash));

CREATE TABLE job_run (                         -- ACL-28: idempotencia del planificador
  key TEXT PRIMARY KEY, scheduled_for TEXT NOT NULL, started_at TEXT, finished_at TEXT,
  status TEXT NOT NULL, error TEXT, credits_used INTEGER);

CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
```

## 6. Configuración (`config.example.toml`)

Los valores por defecto son los de la spec y de `ACLARACIONES.md`. El código lee **solo** de aquí.

```toml
timezone_display = "America/New_York"

[edge]
min_edge_pts = 2.0                 # 7.5
watch_floor_pts = -1.0             # 8.1.2: vigilancia si ≥ −1
suspicious_edge_pts = 10.0         # ACL-22
limit_offset_c = 1                 # bid + 1
min_spread_for_limit_c = 2         # 7.7.1/7.7.2
lineup_move_min_pts = 2.0          # 7.7.3
lineup_kalshi_static_max_c = 1     # 7.7.3: Kalshi "no se movió" si < 1¢
expensive_book_sum_c = 105         # 7.7.4: flag si suma de asks Sí > 105
max_adjust_pts = 5.0               # 7.6
cutoff_min = 10                    # RF-13

[fees]                              # ACL-07
taker_coef = 0.07
maker_ratio_spec = 0.25             # solo para los tests de la spec
[fees.by_type]
quadratic = { taker = 0.07, maker = 0.0 }
quadratic_with_maker_fees = { taker = 0.07, maker = 0.0175 }

[risk]
kelly_divisor = 8                   # ⅛ Kelly
max_stake_pct = 1.5
max_fixture_pct = 3.0
max_day_pct = 8.0
min_stake_pct = 0.1
max_legs_per_fixture = 2            # ACL-17
unconfirmed_multiplier = 0.5        # sin_confirmar / fuente_no_sharp
low_volume_ratio = 0.5              # 7.3 / ACL-16
flag_on_depth_cut = false           # ACL-16
pause_drawdown = 0.20
week_start = "monday"               # bankroll de la semana = balance del lunes (ET)

[pricing]
lambda_lo = 0.2
lambda_hi = 6.0
lambda_tol = 1e-6
overround_h2h_max = 1.06            # ACL-21

[freshness]                         # RNF-04 / ACL-20
max_lag_min = 30
max_lag_lineup_min = 10

[matching]                          # 10.1
max_kickoff_diff_min = 15
fuzzy_min_ratio = 90
kalshi_kickoff_offset_h = 48        # ACL-04
strip_suffixes = ["fc","cf","afc","sc","ac","ssc","1.","as"]

[budget]                            # RNF-02, 5.3
reserve_min_credits = 40
group_kickoffs_within_min = 30

[schedule]                          # ACL-26 (horas ET)
sweep_days = ["mon","thu"]
sweep_time = "10:00"
day_before_offset_h = 18
lineup_offsets_min = [75, 62]
reminder_offset_min = 77
kalshi_poll_seconds = 90
lineup_window_end_min = 10
closing_pinnacle_offset_min = 5     # fase 2
closing_kalshi_offset_min = 1       # fase 2

[review]                            # 7.10
first_checkpoint = 100
second_checkpoint = 200
multiplier_after_first = 0.5
closing_max_spread_c = 4

[kalshi]
base_url = "https://api.elections.kalshi.com/trade-api/v2"
retries = 3
fee_cache_hours = 24

[oddsapi]
base_url = "https://api.the-odds-api.com/v4"
regions = "eu"
bookmaker = "pinnacle"
retries = 3

[leagues.epl]
oddsapi_key = "soccer_epl"
kalshi_game_series = "KXEPLGAME"
kalshi_total_series = "KXEPLTOTAL"
label = "Premier"
[leagues.laliga]
oddsapi_key = "soccer_spain_la_liga"
kalshi_game_series = "KXLALIGAGAME"
kalshi_total_series = "KXLALIGATOTAL"
label = "LaLiga"
[leagues.seriea]
oddsapi_key = "soccer_italy_serie_a"
kalshi_game_series = "KXSERIEAGAME"
kalshi_total_series = "KXSERIEATOTAL"
label = "Serie A"
[leagues.bundesliga]
oddsapi_key = "soccer_germany_bundesliga"
kalshi_game_series = "KXBUNDESLIGAGAME"
kalshi_total_series = "KXBUNDESLIGATOTAL"
label = "Bundesliga"
[leagues.ligue1]
oddsapi_key = "soccer_france_ligue_one"
kalshi_game_series = "KXLIGUE1GAME"
kalshi_total_series = "KXLIGUE1TOTAL"
label = "Ligue 1"
[leagues.ucl]
oddsapi_key = "soccer_uefa_champs_league"
kalshi_game_series = "KXUCLGAME"
kalshi_total_series = "KXUCLTOTAL"
label = "Champions"
knockout_from = "2027-02-01"        # ACL-08
```

## 7. Planificador (`scheduler.py`)

Un **tick cada 60 s** (APScheduler `IntervalTrigger`) en lugar de cientos de trabajos con fecha. En cada tick:

1. Calcula la lista de trabajos que *deberían* existir ahora a partir de `fixture`, `candidate` y la config (función pura
   `plan_jobs(now, fixtures, watchlist, cfg) -> list[Job]` con clave única).
2. Para cada trabajo vencido cuya clave no esté `done` en `job_run`: lo marca `running`, lo ejecuta, lo marca `done`/`error`.
3. Antes de cualquier llamada a `/odds`, pregunta a `budget.allow(job_kind, remaining)` (ACL-27).

Claves de trabajo: `calendar:{date}`, `sweep:{league}:{date}`, `dayb:{league}:{date_et}`,
`lineup:{league}:{kickoff_grupo_iso}:{75|62}`, `reminder:{fixture_id}`, `kpoll:{fixture_id}:{bucket_90s}`,
`cutoff:{fixture_id}`, `close_pin:{bet_id}`, `close_kal:{bet_id}`.
Un trabajo vencido hace más de su ventana de validez (p. ej. un `lineup:…:75` a T−50) no se ejecuta tras un reinicio: se
marca `skipped`. Así se cumple RNF-10 sin duplicar alertas.

Tests: `plan_jobs` es pura; se prueba con `FakeClock` recorriendo una semana completa y contando créditos (≤ 500/mes con
el calendario típico de 5.3).

## 8. Emparejado (`matcher.py`)

```
normalize(name): minúsculas → quitar acentos (unicodedata NFKD) → partir en tokens por espacios →
                 descartar tokens que estén en strip_suffixes (ANTES de quitar puntuación, para que "1." cuente) →
                 quitar puntuación de cada token (incluido ´ ' . -) → unir con un espacio
                 ("1. FC Köln" → "koln"; "M´gladbach" → "mgladbach"; "AC Milan" → "milan")
link(odds_event, kalshi_event, aliases):
  home_c = canonical('oddsapi', league, odds_event.home_team)   away_c igual
  k_home = canonical('kalshi', league, uuid|code|name del mercado win_home)   k_away igual
  # el local de Kalshi es el primer equipo de "A vs B" en title (validar en spike)
  si todos existen y (home_c, away_c) == (k_home, k_away) y |kickoff_diff| ≤ 15 → 'exact' si ningún alias fue por nombre, si no 'alias'
  si (home_c, away_c) == (k_away, k_home) → NO enlazar, REVISAR "local/visitante invertido"
  si falta algún alias → rapidfuzz.token_sort_ratio ≥ 90 → 'fuzzy' + REVISAR con "/alias X = Y" listo para copiar
  si |kickoff_diff| > 15 → REVISAR "hora no cuadra (¿aplazado?)", sin enlace aceptable
aceptable(link) = (confidence in {exact, alias} and kickoff_diff ≤ 15) or confirmed_by_user
```
Partidos sin pareja en un lado → se registran y salen en el resumen diario (10.1.5).

## 9. Notifier

- `format_alert(kind, data) -> str` es **pura** y tiene test de snapshot contra el ejemplo de 8.4 (con los datos de 9.1).
- Tipos: `APOSTAR`, `VIGILAR`, `REVISAR`, `RECORDATORIO`, `PAUSA`, `REVISION`, más operativos `FALLO_TOMA`, `SIN_CREDITOS`,
  `RESUMEN_DIARIO`.
- Dedupe: `alert_log` con `UNIQUE(type, message_hash)` (ACL-24). Insertar antes de enviar dentro de una transacción; si el
  envío falla, borrar la fila y reintentar en el siguiente tick.
- `--dry-run`: el envío escribe en stdout en vez de Telegram.

## 10. Export CSV (RF-17)

Columnas y orden exactos de la spec §6:
`Fecha | Partido | Pick | Single/combo | Prob justa sin margen (fuente, hora) | Ajuste y motivo | Prob final |
Precio pagado | Tipo de orden | Comisión | Stake % | Precio de cierre | CLV | Resultado`.
Formato de cada celda = el de la "Línea del registro" de 9.1 (`72.46 % (Pinnacle, 04/12 13:02 ET)`, `67¢ × 44`, `$0.18`,
`Gana, +$14.34`). Candidatos no apostados en estado final (`descartado` por edge, `caducado`, `vigilancia` al corte) con
"No apostado" en Precio pagado.

## 11. Despliegue

Recomendado (Q3): segundo servicio de Railway sobre este mismo repo, *Root Directory* = `parlaypro`, comando
`python -m parlaypro`, volumen montado en `/data` y `PARLAYPRO_DB_PATH=/data/parlaypro.db`. No expone puerto en fase 1
(Telegram por long polling). En fase 2 el panel expone un puerto protegido por `DASHBOARD_TOKEN`.
Un solo proceso (RNF-10): no escalar a más de una réplica (duplicaría alertas y el polling de Telegram).
