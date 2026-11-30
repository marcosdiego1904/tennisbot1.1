# Casos de prueba dorados

Todos los valores se **recalcularon** a partir de las fórmulas de la sección 7 (script de verificación, 30 nov 2026).
Donde la spec redondea pasos intermedios y difiere en ±0.01, se indica. Fuente: "spec" = sección 9 de `SPEC.md`;
"ACL" = derivado de `ACLARACIONES.md`.

## Tolerancias (ACL-11)

| Magnitud | Tolerancia |
| --- | --- |
| Probabilidad (en puntos %) | ±0.01 |
| λ | ±0.001 |
| Edge (puntos) | ±0.02 |
| Comisión por contrato (¢) | ±0.005 |
| Kelly f, stake % | ±0.01 pt |
| Precios límite, "no pagar más de", contratos, comisión de orden en $ | **exacto** |

Modelos de comisión:
- `FEE_SPEC` = taker 0.07, maker = ¼ × taker (0.0175). Es el que usa la sección 9 en todos los casos.
- `FEE_TOTALS_REAL` = taker 0.07, maker 0 (series `…TOTAL`, ACL-07).

---

## T1 · De-vig (7.1, RF-06)

| Entrada | Salida |
| --- | --- |
| h2h 3.55 / 3.95 / 2.05 | overround 1.0227; p 27.54 / 24.76 / 47.70 %; no gana local **72.46 %**; no gana visitante 52.30 % |
| totals 2.5 over 1.83 / under 2.07 | overround 1.0295; p_under 46.92 % |
| totals 2.75 over 1.98 / under 1.92 | overround 1.0259; p_under 50.77 % |
| h2h 3.90 / 3.70 / 1.98 | no gana visitante 51.05 % |
| h2h 3.60 / 3.60 / 2.12 | no gana visitante **54.08 %** |
| h2h 3.70 / 3.95 / 1.98 | no gana local 73.72 % |
| h2h con overround 1.07 (p. ej. 2.00 / 3.20 / 3.50 → 1.0982) | flag `overround_alto` (ACL-21) |

## T2 · Poisson y λ (7.2, RF-07)

| Entrada | λ | U2.5 | U3.5 | U4.5 | Fuente |
| --- | --- | --- | --- | --- | --- |
| λ dado = 2.6 | — | 51.8 | 73.6 | 87.7 | spec (tabla 52/74/88, ±1) |
| línea 2.5, p_under 46.92 % | **2.801** | 46.92 | **69.17** | **84.75** | spec 9.1 |
| línea 2.75, p_under 50.77 % | **2.878** | 45.10 | **67.44** | **83.53** | spec 9.3 |
| línea 2.25, over 2.10 / under 1.80 (p_under 53.85 %) | 2.286 | 59.98 | 80.22 | 91.79 | ACL-12 |
| línea 3.0, over 2.05 / under 1.85 (p_under 52.56 %) | 3.069 | 40.80 | 63.18 | 80.36 | ACL-12 |
| línea 3.5, over 1.50 / under 2.70 (p_under 35.71 %) | 4.413 | 18.36 | **35.71** (directo) | 54.86 | ACL-13 |

Propiedad: `P(G ≤ k | λ)` es estrictamente decreciente en λ; la bisección converge en < 50 iteraciones.

## T3 · Comisión (7.4)

Por contrato, taker 0.07: 50¢ → 1.75¢ · 70¢ → 1.47¢ · 80¢ → 1.12¢ · 90¢ → 0.63¢ · 67¢ → 1.548¢ · 48¢ → 1.747¢ · 72¢ → 1.411¢ · 87¢ → 0.792¢ · 88¢ → 0.739¢ · 66¢ → 1.571¢.
Maker `FEE_SPEC` a 67¢ → 0.387¢; a 64¢ → 0.403¢; a 70¢ → 0.368¢.

Por orden (ceil al centavo):

| Contratos | Precio | Coef | Comisión |
| --- | --- | --- | --- |
| 44 | 67¢ | 0.0175 | **$0.18** (spec 9.1) |
| 15 | 50¢ | 0.07 | **$0.27** (spec 9.2) |
| 1 | 50¢ | 0.07 | $0.02 |
| 100 | 50¢ | 0.07 | $1.75 |
| 10 | 90¢ | 0.07 | $0.07 |

Cuidado con el `ceil` de un valor exacto: 100 × 0.0175 × 100 = 175.0000000002 en float → redondear a 9 decimales antes del `ceil`.

## T4 · Edge, rutas, orden, "no pagar más de" (7.5, 7.7, RF-08, RF-09)

### T4.1 Chelsea no gana (spec 9.1), `FEE_SPEC`
p_final 72.46 %. Kalshi ¿Ganará Chelsea?: Sí bid 30 / ask 34 → No bid 66 / ask 70 (spread 4). Empate Sí ask 23; Liverpool Sí ask 48.

| Concepto | Valor |
| --- | --- |
| Ruta A al ask | 70 + 1.47 = 71.47¢ |
| Ruta B al ask | (23 + 1.24) + (48 + 1.75) = 73.99¢ → se elige **A** |
| edge taker a 70¢ | +0.99 |
| Orden | spread 4 ≥ 2 → **límite a 67¢** |
| edge límite a 67¢ (maker) | **+5.07** (la spec escribe +5.08 por redondear antes; tolerancia ±0.02) |
| No pagar más de (límite) | **70¢** (+2.09; 71¢ → +1.09) |
| No pagar más de (taker) | **68¢** (+2.93; 69¢ → +1.96) |
| Suma asks Sí 1X2 | 34 + 23 + 48 = 105 → **sin** `libro_caro` (umbral > 105) |
| Estado | `apostar` → `alertado` |

### T4.2 Unders Chelsea–Liverpool (spec 9.1), λ 2.801

| Pierna | Kalshi No | edge taker | edge límite | Estado |
| --- | --- | --- | --- | --- |
| U2.5 (46.92) | ask 48 | −2.82 (spec −2.83) | — | descartado |
| U3.5 (69.17) | bid 69 / ask 72 | −4.24 | a 70¢: −1.19 con `FEE_SPEC` (spec −1.20); −0.83 con `FEE_TOTALS_REAL` | descartado (mejor edge < −1 con spec; con real = −0.83 → **vigilancia**) |
| U4.5 (84.75) | ask 87 | −3.04 | — | descartado |

Nota: con la comisión real de totales, U3.5 pasa de `descartado` a `vigilancia` (−0.83 ≥ −1). Es el comportamiento correcto
en producción; el test con `FEE_SPEC` mantiene el resultado de la spec.

### T4.3 Tottenham–Arsenal, Arsenal no gana (spec 9.2), `FEE_SPEC`

| Momento | p | Kalshi No | edge taker | edge límite | Resultado |
| --- | --- | --- | --- | --- | --- |
| Sáb 11:30 ET (día antes) | 51.05 % | 48 / 50 | −0.70 | a 49¢: +1.61 | VIGILAR, sin orden |
| Dom 10:15 ET (T−75) | 54.08 % (+3.03) | 48 / 50 (sin cambio) | **+2.33** | — | **APOSTAR a mercado** (7.7.3) |

No pagar más de (taker) **50¢** (51¢ → +1.33). Si en T−62 el ask del No es 53¢ → edge < 2 → `alertado` → `vigilancia` sin alerta.

### T4.4 Dortmund–Schalke U3.5 (spec 9.3), λ 2.878, p 67.44 %, Kalshi No bid 63 / ask 66 (spread 3)

| Concepto | `FEE_SPEC` (spec) | `FEE_TOTALS_REAL` |
| --- | --- | --- |
| edge taker a 66 | −0.13 | −0.13 |
| edge límite a 64 | **+3.04** | +3.44 |
| No pagar más de (límite) | **65¢** (+2.04) | 65¢ (+2.44; 66 → +1.44) |
| No pagar más de (taker) | **63¢** (+2.81) | 63¢ |
| U4.5 (83.53) a ask 88 | −5.21 → descartado | −5.21 |

### T4.5 Reglas sueltas

| Entrada | Esperado |
| --- | --- |
| edge taker ≥ 2 y spread 1¢ | mercado al ask |
| spread 2¢, edge límite a bid+1 ≥ 2 | límite a bid+1 (= ask−1) |
| spread ≥ 2, edge límite < 2, edge taker < 2 | sin orden; si mejor edge ≥ −1 → vigilancia |
| suma asks Sí 1X2 = 106 | flag `libro_caro`, solo límite (aunque aplique 7.7.3 — ACL-14) |
| edge +10.5 | flag `edge_sospechoso`, REVISAR (ACL-22) |
| T−9 min con edge +4 | sin alerta, estado `caducado` si estaba en vigilancia/alertado (RF-13) |
| Profundidad: ask No 50¢ × 15, 51¢ × 40; stake 23 contratos; no pagar más de 50 | recomendar **15** contratos; flag `poco_volumen` **no** (15 ≥ 11.5) (ACL-16) |
| Profundidad: ask 50¢ × 10; stake 23 | `poco_volumen` sí (10 < 11.5) |
| Precio medio ponderado: niveles 70×10, 71×10, 72×20; 25 contratos | (700 + 710 + 360) / 25 = 70.8¢ |

## T5 · Ajuste manual (7.6)

| Entrada | Esperado |
| --- | --- |
| `/ajuste 17 +3 lesión del central` | p_final = p_fair + 0.03; se recalcula y re-alerta si cambia la orden |
| `/ajuste 17 +6 …` | pierna `descartado`, motivo "el mercado sabe algo", final (no re-evaluable) |
| `/ajuste 17 -2` (sin motivo) | rechazado: "falta el motivo" |
| Ajuste a las 10:00 y toma Pinnacle con `last_update` 10:05 | ajuste retirado y aviso (ACL-23) |

## T6 · Stake (7.8, RF-10), bankroll $2,000

| Caso | c | f | ⅛ | Resultado |
| --- | --- | --- | --- | --- |
| 9.1 Chelsea, p 72.46, límite 67 + 0.387 | 0.6739 | 15.54 % | 1.94 % | tope **1.5 % = $30 → 44 contratos** |
| 9.2 Arsenal, p 54.08, mercado 50 + 1.75 | 0.5175 | 4.83 % | **0.60 %** | **$12.08 → 23 contratos** (recortado a 15 por profundidad, T4.5) |
| 9.3 U3.5, p 67.44, límite 64, `FEE_SPEC`, `sin_confirmar` | 0.6440 | 8.54 % (spec 8.53) | 1.07 % | × 0.5 = **0.53 %** = $10.68 (spec $10.66) → **16 contratos** |
| 9.3 con `FEE_TOTALS_REAL` | 0.6400 | 9.57 % | 1.20 % | × 0.5 = 0.60 % = $11.96 → 18 contratos |
| `sin_confirmar` + `fuente_no_sharp` | | | | m = 0.5 (no 0.25) |
| stake resultante 0.09 % tras recortes | | | | sin apuesta |

Fórmula de contratos: `floor(stake_usd / c)` con `c` en dólares incluida la comisión por contrato (sin `ceil`).

### T6.1 Topes de exposición (spec 9.4), en orden, mismo día

| # | Candidato | Calculado | Abierto antes (partido / día) | Final | Motivo |
| --- | --- | --- | --- | --- | --- |
| 1 | Chelsea no gana | 1.50 | 0 / 0 | 1.50 | — |
| 2 | U3.5 Chelsea–Liverpool | 1.50 | 1.50 / 1.50 | 1.50 | partido llega a 3 % |
| 3 | Tercera pierna del mismo partido | 1.00 | 3.00 / 3.00 | 0 | tope partido y máx. 2 piernas (ACL-17) → VIGILAR |
| 4 | Dortmund–Schalke U3.5 | 0.53 | 0 / 3.00 | 0.53 | — |
| 5–8 | Cuatro singles de 1.2 | 1.2 c/u | — / 3.53 | 1.2, 1.2, 1.2, **0.87** | el 4.º se recorta al 8 % |
| 9 | Otro de 1.0 | 1.00 | — / 8.00 | 0 | VIGILAR "tope diario" |

(Para este test, cada candidato se convierte en `bet` con su stake final antes de evaluar el siguiente.)

## T7 · Bankroll y revisiones (spec 9.6, 7.10)

| Entrada | Esperado |
| --- | --- |
| peak 2300, balance 1840 | drawdown 20.0 % → `paused`, alerta PAUSA; APOSTAR → VIGILAR stake 0 |
| `/bankroll 1900` estando en pausa | `paused = false`, peak sigue 2300 |
| `/bankroll 2500` | balance 2500, peak 2500 |
| lunes 2150, miércoles 1990 | stakes de toda la semana sobre $2,150 |
| 100 apuestas, CLV medio −0.4¢ | REVISION, `review_multiplier = 0.5` (ACL-19) |
| 200 apuestas, CLV ≤ 0 | REVISION "parar", ninguna APOSTAR más (`scanner_stopped`) |
| 100 apuestas, CLV +1.8¢, P/L −$60 | sin cambios |

## T8 · Emparejado (spec 9.5, 10.1)

| Kalshi | The Odds API | Δ hora | Esperado |
| --- | --- | --- | --- |
| Chelsea / Liverpool (alias en ambos lados) | Chelsea / Liverpool | 0 | `exact` |
| Man City | Manchester City | 0 | `alias` (alias existe), se evalúa |
| Atlético (sin alias) | Atletico Madrid | 0 | `fuzzy` → REVISAR con `/alias Atlético = Atletico Madrid` |
| Inter | Inter Milan | 0 | `fuzzy`; tras `/alias` → `alias` en la siguiente toma |
| PSG | Paris Saint Germain | 120 min | REVISAR "hora no cuadra", sin APOSTAR |
| Local y visitante invertidos | | 0 | no se enlaza, REVISAR |
| `PAR` en Ligue 1 | Paris FC | | no debe resolver a Parma (ACL-06) |
| Cualquier `fuzzy` con edge +8 | | | nunca APOSTAR |
| normalize("1. FC Köln") | | | "koln" |
| normalize("M´gladbach") | | | "mgladbach" |

## T9 · Clientes (con fixtures JSON reales guardados en el spike)

- Kalshi: `"0.5500"` → 55; `"0.0000"` → 0; tamaño `"3791.82"` → 3791.82; libro `{"yes_dollars": [["0.53","302"],["0.55","5"]]}`
  → mejor bid Sí 55, ask No 45 × 5.
- Kalshi: mercado de totales `floor_strike 3.5` → `kind = over_3.5`; sufijo `-4` irrelevante.
- Kalshi: `rules_primary` sin la frase "does not include extra time or penalties" → `counts_extra_time = true`.
- Kalshi: `close_time 2026-12-08T16:30:00Z` → inicio 2026-12-06T16:30:00Z.
- Odds API: outcomes mapeados por nombre (el orden en el JSON puede variar). Sin Pinnacle → sin snapshot.
- Odds API: lee `x-requests-remaining`; con 39 → `budget.allow("barrido") == False`, `allow("alineaciones") == True`; con 0 → nada.

## T10 · Simulaciones de punta a punta (`test_e2e_simulations.py`)

Con `FakeClock`, clientes falsos que sirven los datos inventados de la sección 9 y Telegram a una lista en memoria:

1. **9.1 completo**: toma día antes vie 4 dic 13:02 ET → una única alerta APOSTAR cuyo texto coincide con 8.4
   (salvo el id); `/apostado 17 44 67 limite` → `bet` con fee $0.18; toma T−75 con 3.70/3.95/1.98 y No ask 72 → **ninguna**
   alerta nueva; recordatorio enviado entre T−80 y T−75.
2. **9.2**: VIGILAR el sábado; APOSTAR a mercado en T−75 con "compra 15 a 50¢; no subas a 51¢"; en T−62 con ask 53 → sin alerta.
3. **9.3**: APOSTAR límite 64¢; tras `/sinconfirmar 23` → stake 0.53 % / 16 contratos y alerta actualizada.
4. **Reinicio**: matar el proceso tras la alerta de 9.1 y arrancar de nuevo con la misma BD → 0 alertas duplicadas, 0 tomas repetidas.
5. **Corte**: una pierna con edge +4 evaluada a T−9 → sin alerta, `caducado`.
6. **Créditos**: semana tipo (≈ 10 partidos por liga) → créditos usados ≤ 125/semana; con `remaining = 39` no hay barridos.
