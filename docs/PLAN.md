# Plan de construcción

> **Estado (1 dic 2026):** fase 1 implementada (M0–M3, M5–M10) con 108 tests en verde. Pendiente: spike con claves (M4) y puesta en marcha real (M11). Ver notas en cada hito.

Hitos en orden. Cada uno se cierra con `pytest` en verde, casillas marcadas aquí y un commit que cite los ids.
Los hitos M1–M3 son puro cálculo y no necesitan claves: se pueden hacer mientras Marcos consigue `ODDS_API_KEY` y el bot de Telegram.

Puertas de la spec (10.4): **Spike** → **Fase 1** → **Fase 2** → **Fase 3**. No se empieza una fase sin pasar la puerta anterior.

---

## M0 · Andamiaje
- [x] `requirements.txt`, `requirements-dev.txt`, `pyproject.toml` (pytest), `.python-version` (3.12), `Procfile`, `railway.toml`, `config.toml`.
- [x] `config.py`: TOML → acceso por atributo de solo lectura; una clave que falta es un error.
- [x] `models.py`, `timeutil.py` (UTC↔ET, `sáb 5 dic 07:30 ET`); el reloj falso vive en `tests/fakes.py`.
- [x] `db.py` con el esquema y migración idempotente al arrancar.
- [x] `.gitignore`: `data/*.db`, `.venv/`.

**Hecho cuando:** `pip install -r requirements-dev.txt && pytest` pasa (`tests/test_infra.py`).

## M1 · `pricing` (7.1, 7.2 · RF-06, RF-07)
- [x] `devig`, `poisson_cdf`, `solve_lambda` (líneas .5, enteras y de cuarto — ACL-12/13), `unders_from_lambda`, `fair_price`.
- [x] Flag `overround_alto` (ACL-21).

**Hecho cuando:** T1 y T2 de `TESTS.md` en verde.

## M2 · `edge` (7.3–7.5, 7.7 · RF-08, RF-09)
- [x] `fee_per_contract`, `order_fee_usd` (ceil seguro), `FeeModel` y mapeo `fee_type` (ACL-07).
- [x] `walk_book` (precio medio ponderado), `contracts_available_at(levels, max_price)`.
- [x] Rutas A y B (ACL-15), `max_price` taker/límite, orden según ACL-14, flags `libro_caro`, `poco_volumen`, `edge_sospechoso`, `menos_10_min`.
- [x] Ajuste manual: límites y validación (7.6, ACL-23) como función pura `apply_adjustment`.

**Hecho cuando:** T3, T4 y T5 en verde, con `FEE_SPEC` y con `FEE_TOTALS_REAL`.

## M3 · `risk` y `state` (7.8, 8.2 · RF-10, RF-13, RF-16)
- [x] `kelly_fraction`, `size` con m, tope 1.5 %, partido 3 %, día 8 %, mínimo 0.1 %, máx. 2 piernas, `review_multiplier`, pausa.
- [x] `state.transition` con la tabla de ACL-24 y los `blockers` de `ARQUITECTURA.md §4`.

**Hecho cuando:** T6, T6.1 y T7 (parte pura) en verde; tests de cada fila de la tabla de ACL-24.

## M4 · Spike (10.3) — **PUERTA** · pospuesto por Marcos (parte Kalshi hecha en `SPIKE.md`)
Necesita de Marcos: `ODDS_API_KEY`, bot de Telegram (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`) y la orden manual de 1 contrato.
- [ ] `scripts/spike_kalshi.py`: para las 12 series, guarda en `tests/fixtures/kalshi/` un `markets` por serie, 3 eventos y 3 orderbooks; imprime equipos, líneas de totales, fee_type, comprobación de `close_time − 48 h`. No gasta nada.
- [ ] `scripts/spike_oddsapi.py --confirm`: `/sports` (0), `/events` de las 6 ligas (0), `/odds` h2h+totals de las 6 ligas (12 créditos). Guarda JSON en `tests/fixtures/oddsapi/`, mide `taken_at − last_update`, lista líneas de totales de Pinnacle, apunta `x-requests-used` antes/después.
- [ ] Construir `data/aliases.csv` con los equipos de ambas fuentes de una jornada completa + `scripts/seed_aliases.py`. Emparejado 100 % de la jornada (spec 10.4).
- [ ] Confirmar orden local/visitante Kalshi vs Odds API y la hora `close_time − 48 h` en todos los partidos de la jornada.
- [ ] Telegram: mensaje de prueba al chat id; comprobar que ignora otro chat.
- [ ] Marcos: orden real de 1 contrato límite (maker) en un 1X2 y 1 a mercado (taker) en un total; apuntar comisión cobrada.
- [ ] Rellenar `SPIKE.md` entero; actualizar `ACLARACIONES.md` si algo cambia (sobre todo ACL-04, ACL-07, ACL-20).

**Hecho cuando:** las 8 preguntas de `SPIKE.md` respondidas y la jornada emparejada al 100 %.

## M5 · Clientes (RF-01, RF-02, RF-04, RF-05 · RNF-02, RNF-05)
- [x] `odds_client`: `events(league)`, `odds(league, markets)`; lee cabeceras de créditos; 3 reintentos con backoff; mapea outcomes por nombre.
- [x] `kalshi_client`: `markets(series)`, `event_markets(event_ticker)`, `orderbook(ticker, depth)`, `series_fee(series)`; conversión dólares→centavos (ACL-02); `kind`/`line`/`counts_extra_time`/`rules_text_hash`; respeta `x-ratelimit-*` (ACL-10).
- [x] `budget`: `allow(kind, remaining)` (ACL-27).

**Hecho cuando:** T9 en verde usando solo las fixtures del spike (`respx`), sin red.

## M6 · `matcher` (RF-03 · 10.1)
- [x] `normalize`, `canonical`, `link`, `acceptable`; sugerencia fuzzy con comando `/alias` listo.
- [x] Construcción de `fixture` + `match_link` + `kalshi_market` desde calendario y mercados.

**Hecho cuando:** T8 en verde y la jornada real del spike se empareja al 100 % desde las fixtures.

## M7 · `evaluator` y persistencia (8.3 · RF-15 · RNF-06)
- [x] Repositorios en `db.py`: insertar tomas, upsert `candidate`, insertar `candidate_eval`, leer exposición abierta (ACL-18).
- [x] `evaluator.run_for_league(snapshot_set, quotes, now)`: los 8 pasos de 8.3; guarda ids de tomas; produce la lista de alertas a enviar.
- [x] Regla 7.7.3: obtener la toma Pinnacle anterior y las quotes asociadas (`PrevContext`).

**Hecho cuando:** tests de integración con BD temporal reproducen los estados de 9.1–9.3.

## M8 · `notifier` y `commands` (RF-11, RF-12, RF-14 · 8.4, 8.5)
- [x] `format_alert` puro para los 6 tipos + operativos; snapshot exacto del ejemplo 8.4.
- [x] Dedupe por `alert_log` (ACL-24). Modo `--dry-run` a stdout.
- [x] Parser puro de `/apostado`, `/ajuste`, `/sinconfirmar`, `/descartar`, `/alias`, `/bankroll`, `/hoy`, `/creditos` con mensajes de error claros; acciones sobre BD.
- [x] Filtro de chat id (RNF-08).

**Hecho cuando:** test de snapshot 8.4 y tests de cada comando (válido e inválido).

## M9 · `scheduler` (5.3, 8.1 · RNF-03, RNF-10)
- [x] `plan_jobs` puro + tick de 60 s + `job_run` (ACL-26, ACL-28).
- [x] Barrido, día antes, recordatorio, ventana (2 tomas Pinnacle + Kalshi cada 90 s), corte T−10, agrupación ≤ 30 min, reserva < 40.
- [x] Alerta `FALLO_TOMA` cuando una toma falla tras 3 reintentos.
- [x] Resumen diario (partidos sin pareja, créditos, candidatos).

**Hecho cuando:** simulación de una semana con `FakeClock` cumple el presupuesto (T10.6) y no repite trabajos tras reinicio.

## M10 · `ledger` fase 1 (RF-15, RF-16, RF-17)
- [x] `bet` desde `/apostado` con comisión calculada por la regla de ceil; exposición recalculada.
- [x] `bankroll` diario, peak, drawdown, pausa, balance del lunes (ACL-25).
- [x] Export CSV con el formato exacto (ARQUITECTURA §10) + `scripts/export_csv.py`.

**Hecho cuando:** T7 (parte de BD) y test de CSV contra la "Línea del registro" de 9.1.

## M11 · Integración y puesta en marcha — **PUERTA FASE 1**
- [x] `__main__.py`: arranque, migración, scheduler, bot; apagado limpio; `/health`.
- [x] T10 en verde (9.1, 9.2, 9.3, reinicio, corte, ajuste > 5, emparejado dudoso, créditos por semana).
- [ ] `--dry-run` de 48 h con datos reales (Kalshi en vivo, Odds API con el presupuesto) revisado por Marcos.
- [ ] Despliegue en Railway (ARQUITECTURA §11): mismo servicio del tenis; `README.md` documenta los pasos.
- [ ] 2 semanas en real sin cálculos erróneos ni emparejados falsos, ≤ 500 créditos/mes (criterio de la spec).

---

## Fase 2 (solo tras la puerta de la fase 1)
- [ ] M12 · Cierre automático T−5 Pinnacle / T−1 Kalshi, CLV Kalshi y CLV sharp (RF-18, 7.10). Caso 9.1: cierre 72¢, CLV +5¢, CLV sharp +6.33.
- [ ] M13 · Liquidación desde Kalshi (`result` del mercado; `void`/fair price por aplazamiento) y P/L (RF-19). Caso 9.1: +$14.34.
- [ ] M14 · Panel web de solo lectura (RF-20), FastAPI con `DASHBOARD_TOKEN`.
- [ ] M15 · Revisiones automáticas a 100/200 (RF-21, ACL-19).
- [ ] M16 · Combos con precio real introducido por Marcos (RF-22, 7.9): reparto de λ por mínimos cuadrados y rejilla 0–10 × 0–10.
- [ ] **Puerta:** CLV rellenado solo en ≥ 95 % de las apuestas durante 2 semanas.

## Fase 3 (opcional; solo si CLV medio > 0 tras 100 apuestas)
- [ ] M17 · `executor`: orden límite autenticada tras "Sí" explícito por orden en Telegram (botones inline), cancelación si deja de haber edge (RF-23). Firma RSA-PSS copiada de `app/kalshi_client.py`. Clave con permiso mínimo.
