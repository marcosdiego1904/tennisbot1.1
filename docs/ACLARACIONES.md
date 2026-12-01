# Aclaraciones y decisiones sobre la spec

Resultado de revisar `SPEC.md` contra los datos reales de Kalshi (30 nov 2026) y de recalcular las cifras de la sección 9.
Cada punto tiene un id `ACL-NN` para citarlo en código y commits.

- **DECIDIDO**: se implementa así. Contradice o completa la spec por un motivo que se explica.
- **PENDIENTE MARCOS**: se implementa con el valor por defecto indicado, **siempre en configuración**, hasta que
  Marcos confirme. Cambiarlo no debe requerir tocar código.

---

## A. Datos de Kalshi (verificados en vivo)

### ACL-01 · Series de Kalshi confirmadas — DECIDIDO
Las series de la tabla de la sección 2 ya no son "a confirmar". Ver `APIS.md §1.2`.

| Liga | Ganador/empate (1X2) | Totales |
| --- | --- | --- |
| Premier League | `KXEPLGAME` | `KXEPLTOTAL` |
| LaLiga | `KXLALIGAGAME` | `KXLALIGATOTAL` |
| Serie A | `KXSERIEAGAME` | `KXSERIEATOTAL` (existe; 0 mercados abiertos el 30 nov) |
| Bundesliga | `KXBUNDESLIGAGAME` | `KXBUNDESLIGATOTAL` |
| Ligue 1 | `KXLIGUE1GAME` | `KXLIGUE1TOTAL` |
| Champions League | `KXUCLGAME` | `KXUCLTOTAL` (existe; 0 mercados abiertos el 30 nov) |

Van en configuración (`[leagues.*]`), no en el código. Si una serie de totales no tiene mercados para un partido,
las piernas de under de ese partido no existen (no es un error; se registra `sin_mercado_kalshi` para esa pierna).

### ACL-02 · Precios en dólares como texto — DECIDIDO
Kalshi ya **no** devuelve `yes_bid`/`yes_ask`/`last_price` en centavos enteros (lo que usa el bot de tenis de la raíz y
documenta su README). Devuelve `yes_bid_dollars: "0.5500"`, `no_ask_dollars`, `last_price_dollars`, y tamaños/volúmenes
con sufijo `_fp` como texto decimal (`"3791.82"`, admite fracciones de contrato).
El `kalshi_client` convierte en el borde: `cents = int((Decimal(s) * 100).quantize(Decimal(1)))`. Tamaños y volumen a `float`.
Si algún día aparecen campos con otro nombre, el cliente falla ruidosamente (test con fixture real), no adivina.

### ACL-03 · Libro de órdenes — DECIDIDO
`GET /markets/{ticker}/orderbook` devuelve `{"orderbook_fp": {"yes_dollars": [[precio, cantidad], ...], "no_dollars": [...]}}`,
**solo bids**, ordenados de menor a mayor precio (el mejor bid es el **último** elemento). Coincide con la spec 5.2:
`ask_No = 100 − mejor bid_Sí`, `ask_Sí = 100 − mejor bid_No`. Los niveles del ask del No son los bids del Sí recorridos
de mayor a menor (nivel con bid_Sí = 55 → ask_No = 45 con esa misma cantidad).
Para la toma rápida (top of book) también sirve `GET /markets?event_ticker=...`, que trae `yes_bid_dollars`,
`yes_ask_dollars`, `no_bid_dollars`, `no_ask_dollars`, `yes_bid_size_fp`, `yes_ask_size_fp`. El tamaño del ask del No es
`yes_bid_size_fp`. Usa el orderbook (profundidad) solo cuando haga falta el precio medio ponderado (7.3).

### ACL-04 · Hora de inicio del partido — DECIDIDO
Kalshi no expone la hora de inicio directamente. Observado en todas las series:
- `close_time` = inicio + 48 h (exacto en todos los partidos revisados; Tottenham–Arsenal 6 dic: inicio 16:30Z, `close_time` 2026-12-08T16:30Z).
- `occurrence_datetime` / `expected_expiration_time` = inicio + 3 h en `…GAME` y inicio + 4 h en `…TOTAL` (inconsistente: **no usar**).

Decisión: la **hora oficial** del partido es `commence_time` de The Odds API. Para emparejar, la hora Kalshi es
`close_time − 48 h` (configurable: `matching.kalshi_kickoff_offset_h = 48`). El spike debe confirmarlo en una jornada completa.
Además, el event ticker lleva la fecha (`KXEPLGAME-26DEC06TOTARS` → 2026-12-06): úsala como comprobación adicional.

### ACL-05 · Enlace entre el evento 1X2 y el de totales — DECIDIDO
Ambas series comparten el sufijo del evento: `KXEPLGAME-26DEC06TOTARS` ↔ `KXEPLTOTAL-26DEC06TOTARS`.
El sufijo `26DEC06TOTARS` = fecha + código local + código visitante. Se enlazan por ese sufijo dentro de la misma liga.

### ACL-06 · Códigos de equipo y alias — DECIDIDO
Cada mercado 1X2 tiene sufijo de ticker con el código del equipo (`-TOT`, `-ARS`, `-TIE`), `yes_sub_title` con un nombre
corto ("Atletico", "Bilbao", "Vallecano", "M´gladbach") y `custom_strike.soccer_team` con un **UUID estable** del equipo.
Los códigos **no son únicos entre ligas** (`PAR` = Parma en Serie A y Paris FC en Ligue 1; `LEV` = Levante y Leverkusen).
Decisión: `team_alias` guarda para `source='kalshi'` el UUID (`alias_kind='uuid'`), el código por liga
(`alias_kind='code'`, único por (`league`, `alias`)) y el nombre (`alias_kind='name'`). El emparejado busca primero por UUID,
luego por (liga, código), luego por nombre normalizado. Se añade la columna `alias_kind` a `team_alias` (no contradice la spec).
En Champions los equipos de fuera de las 5 ligas (Bodoe/Glimt, LASK, Sabah…) también necesitan alias.

### ACL-07 · Comisión maker distinta por serie — DECIDIDO (validar con orden real)
`GET /series/{ticker}` devuelve `fee_type` y `fee_multiplier`. Verificado:
- Series `…GAME`: `fee_type = quadratic_with_maker_fees`, multiplicador 1 → taker `0.07·P·(1−P)`, maker = ¼ del taker (spec 7.4).
- Series `…TOTAL`: `fee_type = quadratic`, multiplicador 1 → taker igual, **maker = 0**.

Decisión: `edge` recibe un `FeeModel(taker_coef, maker_coef)` por mercado. El cliente lo construye desde `fee_type` de la
serie (cacheado 24 h) con este mapeo en configuración:
`quadratic → (0.07, 0.0)`, `quadratic_with_maker_fees → (0.07, 0.0175)`; `fee_multiplier` multiplica ambos.
Un `fee_type` desconocido → la pierna no existe y se manda REVISAR (no se adivina).
**Consecuencia en la spec:** el caso 9.3 (U3.5 Dortmund–Schalke) se calculó con maker = ¼. Con la comisión real de
totales (maker 0) las cifras cambian. `TESTS.md` conserva los números de la spec como test de las funciones puras con el
modelo de la spec, y añade el caso con el modelo real. El spike sigue debiendo confirmar el redondeo con una orden de 1 contrato.

### ACL-08 · Reglas de 90 minutos — DECIDIDO
`rules_primary` de 1X2 y totales (incluida Champions) dice: *"after 90 minutes plus stoppage time (does not include extra
time or penalties)"*. Se guarda `rules_text_hash` = sha256 de `rules_primary + rules_secondary` normalizados.
`counts_extra_time = false` solo si `rules_primary` contiene la frase `does not include extra time or penalties`;
en cualquier otro caso `true` → no comparable (ver regex en `ARQUITECTURA.md`). Si el hash de una serie cambia respecto al
último visto, se manda REVISAR una vez.
El aviso de la spec "Revisar si el mercado cuenta la prórroga" en eliminatorias de Champions se mantiene como texto de la
alerta cuando `is_knockout = true` (aunque las reglas digan que no la cuenta).
`is_knockout`: Champions con fecha ≥ inicio de los playoffs (configurable `leagues.ucl.knockout_from = "2027-02-01"`).

### ACL-09 · Totales en Kalshi — DECIDIDO
Un mercado por línea (0.5 … 5.5), `strike_type = greater`, `floor_strike = N.5`, título "Will over N.5 goals be scored?".
El sufijo del ticker es `N.5 + 0.5` (`-3` = over 2.5, `-4` = over 3.5, `-5` = over 4.5). Under N.5 = **comprar No** en el
over N.5. Identificar la línea por `floor_strike`, no por el sufijo.

### ACL-10 · Límites de peticiones de Kalshi — DECIDIDO
`/orderbook` respondió con `x-ratelimit-limit: 600`, `x-ratelimit-cost: 10`, `x-ratelimit-reset` en segundos.
El cliente lee esas cabeceras y espera si `remaining < cost`. En la ventana de alineaciones, prioriza
`/markets?event_ticker=` (1 llamada da los 3 mercados 1X2 con top of book) y solo pide `/orderbook` para la pierna que
va a alertar. Ante 429: backoff (RNF-05).

## B. Cálculo

### ACL-11 · Redondeo y tolerancias — DECIDIDO
La sección 9 redondea pasos intermedios (p. ej. usa 72.46 − 67.38 = +5.08, mientras que sin redondeo intermedio da
+5.07). El código **no redondea nada** hasta mostrar. Los tests usan las tolerancias de `TESTS.md`
(probabilidades ±0.01 pt, λ ±0.001, edges ±0.02 pt, comisiones ±0.005 ¢). Los "no pagar más de" y contratos son enteros
y deben coincidir exactos.

### ACL-12 · Líneas asiáticas — DECIDIDO
Concreta 7.2. Línea `L` de cuarto (x.25 / x.75) = media de las líneas `L − 0.25` y `L + 0.25`. Para cada mitad del under:
- línea .5 `h`: gana si G < h, pierde si G > h.
- línea entera `n`: gana si G < n, devuelve si G = n, pierde si G > n.

`W` = media de las probabilidades de ganar de las mitades, `Lp` = media de las de perder.
Valor implícito justo = `W / (W + Lp)`. Se busca λ por bisección en [0.2, 6] hasta igualar el `p_under` de-vig (tol 1e-6).
Una línea entera (2.0, 3.0) es el caso con una sola "mitad" entera. Verificado: 2.75 con under 50.77 % → λ = 2.878.

### ACL-13 · Si la línea principal es 1.5 o 3.5 — DECIDIDO
λ se obtiene de esa línea (P(G ≤ k) = p_under). La probabilidad de esa línea se usa directamente (spec 7.2) y las demás por Poisson.

### ACL-14 · Orden de aplicación de las reglas de 7.7 — DECIDIDO
Para cada pierna con su mejor ruta:
1. Si `minutes_to_kickoff < 10` → sin orden (7.7.6).
2. Calcular `edge_taker` (al ask, fee taker) y, si spread ≥ 2¢, `edge_limit` (a bid+1, fee maker).
3. Si flag `libro_caro` → solo límite (paso 5). **`libro_caro` gana sobre la excepción 7.7.3** (opción conservadora).
4. Excepción 7.7.3 (solo en ventana de alineaciones): Pinnacle se movió ≥ 2 pt en `p_fair` de esa pierna desde la toma
   Pinnacle anterior del mismo partido, el ask del mismo lado en Kalshi se movió < 1¢ entre las quotes asociadas a esas dos
   tomas, y `edge_taker ≥ 2` → **mercado**.
5. Si spread < 2¢ y `edge_taker ≥ 2` → **mercado**. Si spread ≥ 2¢ y `edge_limit ≥ 2` → **límite a bid+1**. Si no, sin orden.

El estado (8.2) lo decide `max(edge_taker, edge_limit)`. Con spread exactamente 2¢, bid+1 = ask−1 (válido).
Si spread = 1¢ solo existe `edge_taker`.

### ACL-15 · "Ruta B" con dos órdenes — DECIDIDO
Ruta B = comprar Sí empate + Sí rival. La comisión se calcula y se redondea **por cada orden** (dos `ceil`). El precio
medio ponderado se calcula por separado en cada libro. Contratos de la ruta B = mismo número en ambos mercados.
La orden recomendada (límite/mercado) se decide por pata; si una pata no tiene orden válida, la ruta B no existe.
Spread, `libro_caro` y `poco_volumen` se evalúan por pata.

### ACL-16 · `poco_volumen` frente al caso 9.2 — PENDIENTE MARCOS
La regla 7.3 dice: flag si el tamaño en el mejor ask < 50 % de los contratos del stake. En 9.2 el stake son 23 contratos y
hay 15 en el ask: 15 ≥ 11.5, así que **por la regla no habría flag**, pero el texto de 9.2 sí lo pone.
Lo que la alerta de 9.2 hace en realidad es limitar la cantidad: "compra 15 a 50¢; no subas a 51¢".
Decisión por defecto:
- La flag sigue la regla 7.3 tal cual (`risk.low_volume_ratio = 0.5`).
- **Siempre** se recomienda `contratos = min(contratos_del_stake, contratos disponibles a precio ≤ "no pagar más de")`.
  Si se recorta, la alerta dice "compra N a X¢; no subas a Y¢" (Y = no pagar más de + 1).
- Test 9.2: 15 contratos recomendados; flag `poco_volumen` **no** puesta. Si Marcos prefiere que salga, subir
  `low_volume_ratio` a 0.7 (o ponerla siempre que haya recorte: `risk.flag_on_depth_cut = true`).

### ACL-17 · Máximo 2 piernas por partido — DECIDIDO
La tabla 9.4 aplica "máx. 3 % y máx. 2 piernas por partido", que no aparece en 7.8. Se añade `risk.max_legs_per_fixture = 2`.
Una tercera pierna del mismo partido sale VIGILAR con motivo "máx. 2 piernas por partido".

### ACL-18 · Tope diario: qué "día" — DECIDIDO
El día de exposición es el día de **inicio del partido** en ET (no el día en que se apuesta). Abierto del día = suma de
`stake_pct` de las `bet` no liquidadas cuyos partidos empiezan ese día ET. Abierto del partido = suma de `stake_pct` de las
`bet` de ese `fixture_id`. Los candidatos alertados pero no apostados **no** cuentan como exposición.

### ACL-19 · Reducción por revisión a 100 apuestas — DECIDIDO
7.10 dice "stakes × 0.5"; 9.6 dice "Kelly de ⅛ a 1/16". No son iguales cuando aplica el tope de 1.5 %.
Decisión: multiplicador global `risk.review_multiplier` (1.0 → 0.5 tras la revisión de 100) que se aplica **después** del
tope de 1.5 % y del `m` de `sin_confirmar` (o sea, el stake final × 0.5; el tope efectivo pasa a 0.75 %). Se persiste en BD.

### ACL-20 · Frescura de Pinnacle (RNF-04) — DECIDIDO, revisar tras el spike
Dos controles distintos:
1. **Retraso de la fuente**: `taken_at − pinnacle_last_update` > 30 min (10 min si la toma es de la ventana de
   alineaciones) → toma `stale`, sin APOSTAR.
2. **Edad del precio justo** al recalcular con un libro Kalshi nuevo (en la ventana se refresca Kalshi cada 1–2 min sin
   tomar Pinnacle): solo se usa el `fair_price` de la última toma de la **misma ventana** (T−75 o T−62) y nunca uno de otra
   ventana o del día anterior (RNF-05). Fuera de la ventana no se re-evalúa con Kalshi solo.
Riesgo a medir en el spike: si `last_update` de The Odds API marca el último *cambio* de cuota y no la última
*comprobación*, un mercado tranquilo el día antes saldría siempre `stale`. Si pasa, Marcos decide si relajar el umbral 1.

### ACL-21 · Overround alto — DECIDIDO
`overround_h2h > 1.06` (7.1) → flag `overround_alto` en el `fair_price`; las piernas de ese partido salen REVISAR, no APOSTAR.
Se añade `overround_alto` a la lista de flags.

### ACL-22 · Edge sospechoso — DECIDIDO
De 10.2: `edge > +10` → flag `edge_sospechoso` y alerta REVISAR en lugar de APOSTAR.

### ACL-23 · Ajuste manual con noticia posterior — DECIDIDO
7.6 exige que la noticia sea posterior a `pinnacle_last_update`. El sistema no puede saberlo: `/ajuste` guarda `now()` como
hora del ajuste y el ajuste solo se aplica a `fair_price` de tomas con `pinnacle_last_update` **anterior** a esa hora. Cuando
llega una toma Pinnacle nueva posterior al ajuste, el ajuste deja de aplicarse (Pinnacle ya ha incorporado la noticia) y se
avisa a Marcos: "ajuste de la pierna 17 retirado: hay toma Pinnacle nueva".

## C. Estados y alertas

### ACL-24 · Transiciones de estado — DECIDIDO
Concreta 8.2 (el diagrama no venía en el documento):

| Desde | Hacia | Cuándo | ¿Alerta? |
| --- | --- | --- | --- |
| (nuevo) | `descartado` | mejor edge < −1, o falta dato crítico | No (REVISAR si fue por dato) |
| (nuevo) / `descartado`* | `vigilancia` | −1 ≤ mejor edge < +2 | VIGILAR, una vez por pierna |
| (nuevo) / `descartado`* / `vigilancia` | `apostar` → `alertado` | mejor edge ≥ +2 y pasa todos los filtros | APOSTAR (`apostar` es transitorio: al enviar pasa a `alertado`) |
| `alertado` | `vigilancia` | el edge cae < +2 | **No** (silencioso, caso 9.2) |
| `alertado` | `alertado` | cambia la orden recomendada o el "no pagar más de" ≥ 1¢ hacia abajo | APOSTAR actualizado |
| `alertado` / `vigilancia` | `apostado` | `/apostado` | Confirmación |
| `vigilancia` / `alertado` | `caducado` | T−10 min (RF-13) | No |
| cualquiera salvo `apostado` | `descartado` | `/descartar` o `/ajuste` > ±5 | Confirmación |

\* Solo el descarte **automático** es re-evaluable. Un `/descartar` manual o un ajuste > ±5 ("el mercado sabe algo") es final.
Tras `apostado` no hay más alertas de esa pierna (caso 9.1 paso 10). Una misma pierna (fixture + pick) es **una sola fila**
`candidate` que va actualizando su cálculo; cada toma nueva genera fila nueva en `fair_price` y `candidate_eval` (ver
`ARQUITECTURA.md`) para trazabilidad.
"Una alerta por combinación de estado y precio recomendado": `alert_log.message_hash` = hash de
(`candidate_id`, tipo, orden, precio límite, no pagar más de taker, no pagar más de límite, contratos). Mismo hash → no se envía.
Nunca se sube el "no pagar más de" de una pierna ya alertada (7.7.6).

### ACL-25 · Pausa del bankroll — DECIDIDO
En pausa (RF-16, 9.6): se envía una alerta PAUSA al entrar, y las piernas que habrían sido APOSTAR salen como VIGILAR con
"pausa activa, revisar registro" y stake 0. `/bankroll <usd>` reactiva (pone `paused = false`) y fija el nuevo balance;
el máximo histórico solo sube, nunca baja.
Caída = `(peak − balance) / peak`; pausa si ≥ 0.20 (9.6: 2300 → 1840 = 20.0 % exacto → pausa).

### ACL-26 · Horario de tomas — DECIDIDO (configurable)
- **Barrido**: lunes y jueves a las 10:00 ET. Todas las ligas con partidos en los próximos 7 días.
- **Día antes**: una toma por liga y día ET con partidos, a las `primer_inicio_del_día − 18 h` (así todos los partidos
  de ese día quedan a ≥ T−18 h; el último puede quedar a más de T−24 h, se acepta). Si cae antes de que haya mercado
  Kalshi, se hace igual.
- **Alineaciones**: T−75 y T−62 de cada partido en vigilancia/alertado. Partidos de la misma liga con inicio a ≤ 30 min se
  agrupan: la toma se hace con el **primer** inicio del grupo.
- **Recordatorio**: T−77 (dentro de la ventana T−80..T−75 de RF-12).
- **Kalshi en ventana**: cada 90 s desde T−75 hasta T−10 para partidos en vigilancia/alertado.
- **Cierre (fase 2)**: T−5 Pinnacle (solo mercado apostado), T−1 Kalshi.

### ACL-27 · Presupuesto con poca reserva — DECIDIDO
RNF-02 y 5.3: con `x-requests-remaining < 40` se suspenden barrido y día antes; quedan alineaciones y cierre.
Con `remaining = 0` → alerta "sin créditos" una vez y no se llama. Al arrancar sin dato de créditos, se asume el último
valor guardado en BD. El mes de créditos se reinicia según The Odds API (no se calcula localmente; manda la cabecera).

### ACL-28 · Tabla `job_run` y `candidate_eval` — DECIDIDO
Además de las 11 tablas de la spec se añaden:
- `job_run` (clave única por trabajo, p. ej. `dayb:soccer_epl:2026-12-05`) para que el planificador sea idempotente tras
  un reinicio (RNF-10).
- `candidate_eval`: una fila por evaluación de una pierna (snapshot de todos los números calculados + ids de tomas),
  porque `candidate` es una fila viva por pierna. RNF-06 se cumple vía `candidate_eval`.
- `adjustment`: historial de `/ajuste` (la spec lo guarda en `candidate`; ahí queda el vigente).
- `settings`: pares clave/valor persistentes (`review_multiplier`, `scanner_stopped`, último `credits_remaining`).

## D. Respuestas de Marcos (1 dic 2026) — DECIDIDO

| # | Pregunta | Decisión |
| --- | --- | --- |
| Q1 | Bankroll inicial dedicado | **$500** (`risk.initial_bankroll_usd`); se cambia con `/bankroll` |
| Q2 | Zona horaria de las alertas | **ET** (`America/New_York`) |
| Q3 | Dónde alojar el proceso | **Railway, el mismo servicio y las mismas claves que el bot de tenis**. El tenis queda archivado en `legacy/tennisbot/`; ParlayPro vive en la raíz |
| Q4 | ACL-16 `poco_volumen` | Sí: regla 7.3 literal + recorte a la profundidad con edge |
| Q5 | ACL-14 `libro_caro` frente a 7.7.3 | Sí: gana `libro_caro` (solo límite) |
| Q6 | ACL-19 revisión a 100 | Sí: stake final × 0.5 |
| Q7 | Bot de Telegram | Bot nuevo (@BotFather) |
| Q8 | Spike con orden real | Se pospone: el bot arranca con lo verificado y el spike se completa después |

## E. Decisiones de implementación (1 dic 2026)

### ACL-29 · Calendario cada hora — DECIDIDO
El calendario (`/events`, 0 créditos) y la lectura de mercados Kalshi se repiten **cada hora**
(`schedule.calendar_every_min = 60`), no una vez al día: recoge cambios de hora, totales que Kalshi abre tarde y una
`ODDS_API_KEY` añadida después de arrancar.

### ACL-30 · Alias semilla sin spike — DECIDIDO
`data/aliases.csv` mapea cada código Kalshi (por liga) al nombre **esperado** en The Odds API (el nombre canónico es el
de The Odds API). Si un nombre no coincide, el emparejado cae a `fuzzy` → REVISAR con `/alias` listo, nunca APOSTAR
(falla cerrado). Para sugerir se usa `max(token_sort_ratio, token_set_ratio) ≥ 90`, porque token-sort sola no detecta
"Atlético" ↔ "Atletico Madrid" (spec 9.5); sigue siendo solo una sugerencia. Si el emparejado es bueno, se aprende el UUID
del equipo de Kalshi como alias.

### ACL-31 · Lecturas Kalshi firmadas con las claves existentes — DECIDIDO
Si existen `KALSHI_API_KEY`/`KALSHI_API_SECRET` se firman las lecturas como hacía el bot de tenis; si Kalshi rechaza la
firma (401) se sigue sin firmar. El cliente no tiene ningún método de escritura.

### ACL-32 · Cotización vieja = sin cotización — DECIDIDO
Una cotización Kalshi de más de `kalshi.max_quote_age_min = 10` min no se usa para evaluar (RNF-05).

### ACL-33 · Un trabajo fallido no se repite — DECIDIDO
Los clientes ya reintentan 3 veces con backoff (RNF-05). Si aun así una toma falla, el trabajo queda `failed`, se envía
FALLO_TOMA y no se reintenta (para no gastar créditos dos veces). Un trabajo cortado por un reinicio sí se puede repetir
si sigue dentro de su ventana.

### ACL-34 · Tomas de partidos sin pareja y /alias — DECIDIDO
Las cuotas Pinnacle de una toma se guardan para todos los partidos de la liga, estén o no emparejados con Kalshi
(los créditos ya se gastaron). Tras `/alias`, si el partido queda enlazado y su última toma tiene ≤ 60 min
(`freshness.max_fair_age_rematch_min`), se evalúa en el momento; si es más vieja, se espera a la siguiente toma.
