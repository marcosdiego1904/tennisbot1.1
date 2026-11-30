# Especificación: escáner de singles Kalshi (ParlayPro)

Nov 30, 2026 · @Marcos

El escáner compara cada mercado de fútbol de Kalshi con el precio justo de Pinnacle sin margen y avisa por Telegram solo cuando una apuesta suelta tiene edge neto de +2 puntos o más. Marcos decide y apuesta a mano en la fase 1; la herramienta calcula, alerta y registra.

## 1. Cómo usar este documento y concepto

**Para el chat de construcción:** pega este documento entero como contexto. Es la fuente de verdad de reglas, fórmulas y umbrales. Si algo del código contradice este documento, gana el documento. No hay que reinterpretar la estrategia: hay que implementarla tal cual. Las cifras de las simulaciones (sección 9) sirven como casos de prueba con resultado esperado.

**Concepto.** La ventaja no es analizar mejor que el mercado sharp, sino encontrar precios blandos en Kalshi y reaccionar antes que Kalshi cuando Pinnacle ya se movió por una alineación o una baja. Por eso el sistema es un comparador de precios con disciplina de ejecución, no un modelo predictivo.

**Objetivos medibles**

| Objetivo | Medida | Meta |
| --- | --- | --- |
| Detectar edges sin trabajo manual | Partidos de las 6 ligas escaneados por jornada | 100 % de los que tengan mercado en Kalshi y cuota Pinnacle |
| Alertar a tiempo en la ventana de alineaciones | Retraso entre la toma de Pinnacle y la alerta | Menos de 2 min |
| No apostar sin valor | Alertas con edge neto < +2 | 0 |
| Medir si hay ventaja real | CLV medio registrado por apuesta | Automático desde la fase 2 |
| Quedarse dentro del plan gratis de The Odds API | Créditos usados al mes | 500 o menos |

**Principios de diseño**

1. El precio justo viene siempre del mercado (Pinnacle de-vig). La herramienta nunca inventa probabilidades.
2. Los ajustes por noticias los decide Marcos a mano, como máximo ±5 puntos. La herramienta los guarda con su motivo, no los propone.
3. Si falta un dato crítico (cuota sharp, precio Kalshi ejecutable, emparejado de partido seguro), no hay pierna. Se marca y se avisa, nunca se rellena.
4. Singles primero. Los combos solo se evalúan como excepción (sección 7.9).

## 2. Alcance

Seis competiciones y dos mercados; todo lo demás se ignora al ingerir, no al alertar.

| Competición | Clave The Odds API | Serie Kalshi | Nota |
| --- | --- | --- | --- |
| Premier League | `soccer_epl` | a confirmar en el spike (p. ej. `KXEPLGAME`) |  |
| LaLiga | `soccer_spain_la_liga` | a confirmar |  |
| Serie A | `soccer_italy_serie_a` | a confirmar |  |
| Bundesliga | `soccer_germany_bundesliga` | a confirmar |  |
| Ligue 1 | `soccer_france_ligue_one` | a confirmar |  |
| Champions League | `soccer_uefa_champs_league` | a confirmar | En eliminatorias, la alerta incluye "Revisar si el mercado cuenta la prórroga" |

Las claves de The Odds API y las series de Kalshi se validan en el spike (sección 10.3); las de esta tabla son las esperadas, no confirmadas.

**Mercados soportados**

| Pick | Contrato en Kalshi | Ruta alternativa | Precio justo |
| --- | --- | --- | --- |
| X no gana | Comprar **No** en "¿Ganará X?" | Comprar **Sí** empate + **Sí** rival | 1 − p\_justa(X gana), de `h2h` |
| Under 2.5 / 3.5 / 4.5 | Comprar **No** en "¿Más de N goles?" (o Sí en el under si existe como contrato) | — | `totals` de-vig + Poisson |

Solo cuentan los 90 minutos más el añadido. Si las reglas del contrato Kalshi incluyen prórroga o penaltis, el contrato no es comparable y se descarta.

**Fuera de alcance:** primer tiempo, goles por equipo, ambos marcan, hándicaps, props, apuestas en vivo, otras ligas, Betfair (no disponible en EE. UU.), scraping de OddsPortal.

**Fases**

1. **Escáner + alertas Telegram + registro.** Marcos apuesta a mano en Kalshi y confirma la ejecución desde Telegram.
2. **Panel web + CLV automático.** Precio de cierre, CLV, resumen semanal y revisiones a 100/200 apuestas.
3. **(Opcional) Órdenes límite vía API de Kalshi**, siempre con confirmación explícita en Telegram. Solo se activa si el CLV medio de las primeras 100 apuestas es positivo.

## 3. Requerimientos funcionales

Cada requisito tiene un id para citarlo en el código, los tests y los commits. F = fase en que entra.

| Id | F | Requisito | Criterio de aceptación |
| --- | --- | --- | --- |
| RF-01 | 1 | Cargar el calendario de partidos de las 6 ligas desde The Odds API (`/events`, gratis en créditos) | Cada partido guardado con id externo, equipos, hora UTC y liga |
| RF-02 | 1 | Descubrir los mercados de Kalshi de cada partido (ganador de cada equipo, empate, totales) | Cada partido con sus tickers Kalshi o marcado `sin_mercado_kalshi` |
| RF-03 | 1 | Emparejar partidos Kalshi ↔ Odds API con tabla de alias + hora de inicio (sección 10.1) | Un emparejado dudoso nunca genera alerta de apuesta; genera alerta de revisión |
| RF-04 | 1 | Tomar cuotas Pinnacle `h2h` y `totals` según el calendario de créditos (sección 5.3) | Cada toma guardada con hora de la toma y `last_update` de Pinnacle |
| RF-05 | 1 | Leer el libro de órdenes de Kalshi de cada contrato relevante | Guardar mejor bid, mejor ask, tamaño en el ask, spread, volumen y hora |
| RF-06 | 1 | Quitar el margen (de-vig multiplicativo) y calcular "X no gana" | Coincide con la fórmula 7.1 a 0.01 puntos |
| RF-07 | 1 | Calcular λ desde la línea principal (2.5 o asiática) y derivar U2.5/U3.5/U4.5 por Poisson | Coincide con la tabla de referencia de las instrucciones a ±1 punto |
| RF-08 | 1 | Calcular comisión taker y maker y edge neto por contrato, por ruta (No directo vs Sí empate + Sí rival) | Elige la ruta de menor coste total |
| RF-09 | 1 | Calcular orden recomendada: límite (bid + 1¢) o mercado, y "no pagar más de X¢" | Reglas 7.6 aplicadas; nunca sugiere un precio sin edge ≥ +2 |
| RF-10 | 1 | Calcular stake ⅛ Kelly con topes y reducciones | Tope 1.5 %, 3 % por partido, 8 % por día, mitad si datos sin confirmar |
| RF-11 | 1 | Enviar alerta Telegram con el formato de la sección 8.4 | Una alerta por pierna y estado; sin duplicados si nada cambió |
| RF-12 | 1 | Recordatorio de la ventana de alineaciones 75 min antes de cada partido con candidato | Mensaje enviado entre T−80 y T−75 min |
| RF-13 | 1 | Bloquear apuestas nuevas a menos de 10 min del inicio | Ninguna alerta "apostar" en T−10 min o después |
| RF-14 | 1 | Comandos Telegram para registrar la apuesta real, el ajuste manual y la anulación | `/apostado`, `/ajuste`, `/descartar` (sección 8.5) |
| RF-15 | 1 | Registro de todas las apuestas y también de los candidatos no apostados | Columnas de la sección 6 completas |
| RF-16 | 1 | Bankroll: valor actual, máximo histórico, recálculo semanal y pausa a −20 % | En pausa no se envían alertas "apostar", solo "pausa activa" |
| RF-17 | 1 | Exportar el registro a CSV | Mismo orden de columnas que el registro manual actual |
| RF-18 | 2 | Precio de cierre automático (Kalshi y Pinnacle) en el inicio del partido y cálculo de CLV | Rellenado sin intervención en el 95 % de las apuestas |
| RF-19 | 2 | Liquidación: resultado y P/L desde Kalshi | Coincide con el settlement de Kalshi |
| RF-20 | 2 | Panel: candidatos del día, apuestas abiertas, exposición, CLV medio, curva de bankroll | Accesible solo para Marcos |
| RF-21 | 2 | Revisión automática a 100 y 200 apuestas | Aviso "stakes a la mitad" o "parar" según la regla 7.10 |
| RF-22 | 2 | Evaluar combos solo cuando Marcos introduce el precio real del combo | Veredicto con la regla 7.9 |
| RF-23 | 3 | Colocar órdenes límite en Kalshi tras confirmación en Telegram | Nunca sin un "Sí" explícito por orden; cancela la orden si deja de haber edge |

**Lo que la herramienta no hace:** no inventa ajustes por noticias, no busca alineaciones ni bajas (Marcos las revisa), no sube stakes para recuperar, no persigue una orden que no se ejecutó, no vende posiciones salvo que Marcos lo pida por una noticia nueva.

## 4. Requerimientos no funcionales

La prioridad es la exactitud de los cálculos y no gastar créditos de más; la latencia de minutos es aceptable porque todas las apuestas son pre-partido.

| Id | Tema | Requisito |
| --- | --- | --- |
| RNF-01 | Exactitud | Todas las fórmulas de la sección 7 con tests unitarios usando los números de la sección 9 como casos esperados. Probabilidades en float, precios Kalshi en centavos enteros |
| RNF-02 | Presupuesto | Un contador de créditos lee la cabecera `x-requests-remaining` de cada respuesta. Si quedan menos de 40 créditos, solo se hacen tomas de la ventana de alineaciones. A 0, se avisa y no se llama |
| RNF-03 | Latencia | De la toma de Pinnacle a la alerta Telegram: menos de 2 min. Libro Kalshi en la ventana de alineaciones: cada 1–2 min (la API pública de Kalshi no gasta créditos) |
| RNF-04 | Frescura | Una cuota Pinnacle con `last_update` de más de 30 min (o de más de 10 min dentro de la ventana de alineaciones) se marca `stale` y no genera alerta "apostar" |
| RNF-05 | Fiabilidad | Si una API falla, reintentos con backoff (3 intentos). Nunca se usa un precio de otra toma para rellenar un hueco |
| RNF-06 | Trazabilidad | Cada alerta guarda los ids de las tomas (Pinnacle y Kalshi) de las que salió, para poder reconstruir el cálculo |
| RNF-07 | Zona horaria | Todo se guarda en UTC. Se muestra en ET (America/New\_York), la hora de Kalshi y la de Marcos, a menos que configure otra |
| RNF-08 | Seguridad | Claves (Odds API, Kalshi, Telegram) en variables de entorno, nunca en el repo. El bot de Telegram solo responde al chat id de Marcos. En la fase 3, la clave de Kalshi con el mínimo permiso necesario |
| RNF-09 | Coste | Plan gratuito de The Odds API (500 créditos/mes) y hosting de $0–5/mes. Subir al plan de $30 solo si el CLV de las primeras 100 apuestas lo justifica |
| RNF-10 | Operación | Un solo proceso con planificador; arranca y retoma su estado desde la base de datos tras un reinicio sin duplicar alertas |
| RNF-11 | Configuración | Umbrales (edge mínimo, fracción Kelly, topes, ventanas, frescura) en un archivo de configuración, no en el código. Valores por defecto = los de este documento |
| RNF-12 | Lenguaje | Python 3.12 recomendado (penaltyblog y SDKs de Kalshi están en Python). penaltyblog es referencia opcional: las fórmulas de este documento son la especificación |

## 5. Arquitectura y fuentes de datos

Un solo proceso Python con planificador, una base SQLite y un bot de Telegram bastan para las fases 1 y 2; el cuello de botella son los créditos de The Odds API, no el cómputo.

&#91;embedded content: arquitectura · 11 componentes, fase 3 en línea discontinua\]

Las flechas siguen un partido: tomas → emparejado → precio justo → edge → stake → alerta → Marcos → registro. Todo lo que pasa por cada caja queda en la base de datos.

### 5.1 Módulos

| Módulo | Responsabilidad | Entradas | Salidas |
| --- | --- | --- | --- |
| `scheduler` | Decide qué tomar y cuándo, según calendario y presupuesto | Partidos, créditos restantes, lista de vigilancia | Trabajos de ingesta |
| `odds_client` | Llama a The Odds API, lee cabeceras de créditos | Liga, mercados | `OddsSnapshot` |
| `kalshi_client` | Lista mercados y lee libros de órdenes (público, sin auth) | Serie, ticker | `KalshiQuote` |
| `matcher` | Empareja eventos con alias y hora | Eventos de ambos lados | `Match` con nivel de confianza |
| `pricing` | De-vig, λ, Poisson, "no gana" | `OddsSnapshot` | `FairPrice` por pierna |
| `edge` | Comisión, coste por ruta, edge neto, orden y "no pagar más de" | `FairPrice`, `KalshiQuote`, ajuste manual | `Candidate` |
| `risk` | Kelly, topes, reducciones, pausa | `Candidate`, bankroll, exposición abierta | Stake en % y $ |
| `notifier` | Telegram: alertas, recordatorios, comandos | Candidatos, eventos | Mensajes, `Bet` confirmadas |
| `ledger` | Registro, cierre, CLV, liquidación, revisiones | `Bet`, tomas de cierre | Filas del registro, informes |
| `dashboard` (fase 2) | Panel web de solo lectura | Base de datos | Vistas |
| `executor` (fase 3) | Orden límite autenticada en Kalshi | `Bet` confirmada | Orden, cancelación |

### 5.2 Fuentes

**The Odds API v4.** `GET /v4/sports/{sport}/odds?regions=eu&markets=h2h,totals&bookmakers=pinnacle&oddsFormat=decimal`. Coste = mercados × regiones por llamada: 2 créditos por liga con dos mercados, 1 con uno solo. `GET /v4/sports/{sport}/events` no gasta créditos y da el calendario. `h2h` en fútbol incluye el empate. `totals` suele dar solo la línea principal de Pinnacle (2.5 o asiática 2.25/2.75): las líneas 3.5/4.5 se derivan por Poisson. La API avisa que Pinnacle puede venir con retraso: se guarda `last_update` y se aplica la regla de frescura RNF-04. ([guía v4](https://the-odds-api.com/liveapi/guides/v4/))

**Kalshi Trade API v2 (pública).** Lectura de series, eventos, mercados y libro de órdenes sin autenticación. El libro devuelve solo **bids** de Sí y de No: el ask del No = 100 − mejor bid del Sí, y el ask del Sí = 100 − mejor bid del No. Confirmar en el spike la URL base, los límites de peticiones, las series de fútbol y el texto de reglas (90 minutos, prórroga).

**Telegram Bot API.** Un bot privado; solo responde al chat id configurado.

### 5.3 Presupuesto de créditos (plan gratuito, 500/mes)

La clave es llamar por liga, no por partido, y tomar la ventana de alineaciones solo para la lista de vigilancia: partidos cuyo edge neto del día antes quedó en −1 o más en alguna pierna.

| Toma | Cuándo | Qué se pide | Créditos por semana (estimado) | Al mes |
| --- | --- | --- | --- | --- |
| Calendario | Diario | `/events`, 6 ligas | 0 | 0 |
| Barrido | Lunes y jueves | 6 ligas × `h2h,totals` | 24 | \~104 |
| Día antes | T−24 h a T−18 h, una por liga y día con partidos | \~15 liga-días × 2 | 30 | \~130 |
| Alineaciones | T−75 y T−62 min, solo ligas con partidos en vigilancia | \~6 franjas × 2 tomas × 2 | 24 | \~104 |
| Cierre (CLV, fase 2) | T−5 min, solo el mercado apostado | \~5 apuestas × 1 | 5 | \~22 |
| Reserva | Recordatorios fallidos, partidos aplazados, pruebas | — | — | \~140 |
| **Total** |  |  |  | **\~500** |

Reglas del presupuesto: (1) partidos de la misma liga con inicio a menos de 30 min se agrupan en una sola toma; (2) si la reserva baja de 40, se suspenden barridos y quedan solo alineaciones y cierre; (3) el contador real sale de `x-requests-remaining`, no de esta estimación. Si el CLV justifica más tomas, el plan de $30 (20.000 créditos) permite refrescar cada 5–10 min en las ventanas.

## 6. Modelo de datos

Once tablas; las tomas son inmutables (solo se insertan) y todo cálculo apunta a las tomas de las que salió. Probabilidades en float 0–1, precios Kalshi en centavos enteros, horas en UTC.

| Tabla | Campos principales | Notas |
| --- | --- | --- |
| `team_alias` | `canonical_name`, `league`, `source` (`oddsapi` / `kalshi`), `alias` | Único por (`source`, `alias`). Se rellena a mano y con sugerencias del emparejador |
| `fixture` | `id`, `league`, `home`, `away` (canónicos), `kickoff_utc`, `oddsapi_event_id`, `kalshi_event_ticker`, `is_knockout`, `status` | `status`: programado, aplazado, jugado |
| `match_link` | `fixture_id`, `confidence` (`exact` / `alias` / `fuzzy`), `kickoff_diff_min`, `confirmed_by_user` | Solo `exact` o `alias` con diferencia ≤15 min, o confirmado a mano, puede alertar |
| `kalshi_market` | `ticker`, `fixture_id`, `kind` (`win_home`, `win_away`, `draw`, `over_N`), `line`, `rules_text_hash`, `counts_extra_time` | `counts_extra_time = true` → no comparable |
| `odds_snapshot` | `id`, `fixture_id`, `taken_at`, `pinnacle_last_update`, `market` (`h2h` / `totals`), `line`, `price_home`, `price_draw`, `price_away`, `price_over`, `price_under`, `credits_remaining` | Cuotas decimales tal como llegan |
| `kalshi_quote` | `id`, `ticker`, `taken_at`, `yes_bid`, `no_bid`, `yes_ask`, `no_ask`, `ask_size`, `volume_24h`, `last_price` | Asks derivados: `no_ask = 100 − yes_bid` |
| `fair_price` | `id`, `fixture_id`, `odds_snapshot_id`, `p_home`, `p_draw`, `p_away`, `overround_h2h`, `lambda`, `main_line`, `p_u25`, `p_u35`, `p_u45`, `p_no_home`, `p_no_away` | Una fila por toma de Pinnacle |
| `candidate` | `id`, `fair_price_id`, `kalshi_quote_ids`, `pick` (`no_home`, `no_away`, `u25`, `u35`, `u45`), `route` (`direct_no` / `draw_plus_opp`), `p_fair`, `adjust_pts`, `adjust_reason`, `p_final`, `exec_price_c`, `fee_taker_c`, `fee_maker_c`, `edge_taker`, `edge_limit`, `order_type`, `limit_price_c`, `max_price_taker_c`, `max_price_limit_c`, `stake_pct`, `stake_usd`, `flags`, `state` | `state`: descartado, vigilancia, apostar, alertado, apostado, caducado |
| `bet` | `id`, `candidate_id`, `placed_at`, `contracts`, `avg_price_c`, `order_type`, `fee_paid_usd`, `stake_pct`, `closing_kalshi_c`, `closing_fair_p`, `clv_kalshi_c`, `clv_fair_pts`, `result` (`win` / `loss` / `void`), `pnl_usd` | Lo crea `/apostado`. `closing_*` en fase 2 |
| `bankroll` | `date`, `balance_usd`, `peak_usd`, `drawdown_pct`, `paused` | Una fila por día; el recálculo semanal usa la del lunes |
| `alert_log` | `id`, `candidate_id`, `type`, `sent_at`, `message_hash` | Evita duplicados |

`flags` es una lista: `sin_confirmar` (mitad de stake), `fuente_no_sharp`, `stale`, `prorroga`, `libro_caro` (suma de asks > 105¢), `poco_volumen`, `menos_10_min`.

**Registro (export CSV, mismo orden que el registro manual):** Fecha | Partido | Pick | Single/combo | Prob justa sin margen (fuente, hora) | Ajuste y motivo | Prob final | Precio pagado | Tipo de orden | Comisión | Stake % | Precio de cierre | CLV | Resultado. Los candidatos no apostados también se exportan, con "No apostado" en Precio pagado y su precio de cierre, para saber si el filtro deja pasar valor.

## 7. Fórmulas exactas

Estas fórmulas son la especificación; los números de la sección 9 son sus casos de prueba. Notación: p = probabilidad (0–1), P = precio Kalshi en dólares (0.67 = 67¢), edges en puntos porcentuales.

### 7.1 Quitar el margen (multiplicativo)

```latex
p_i = \frac{1/o_i}{\sum_j 1/o_j} \qquad \text{overround} = \sum_j 1/o_j
```

Para `h2h`: j = local, empate, visitante. Para `totals`: j = over, under. "X no gana" = 1 − p(X gana). Se guarda el overround; si supera 1.06 en `h2h` se marca la toma como sospechosa (Pinnacle suele estar en 1.02–1.04).

### 7.2 Goles esperados λ y unders por Poisson

```latex
P(G \le k \mid \lambda) = \sum_{i=0}^{k} \frac{e^{-\lambda}\lambda^i}{i!} \qquad U_{k+0.5} = P(G \le k)
```

**Línea principal 2.5 (o 1.5, 3.5):** buscar λ por bisección en \[0.2, 6\] hasta que P(G ≤ 2 | λ) = p\_under de-vig (tolerancia 1e-6). Luego U2.5 = P(G≤2), U3.5 = P(G≤3), U4.5 = P(G≤4). Si la línea principal es 3.5, se usa directamente su p\_under para U3.5 y Poisson solo para las otras.

**Línea asiática (2.25, 2.75, 3.0):** la apuesta se divide en dos mitades (2.75 = 2.5 + 3.0) y en una línea entera el resultado exacto se devuelve. Para cada λ candidato se calcula la probabilidad implícita justa del under como W / (W + L), donde W = probabilidad media de ganar y L = probabilidad media de perder de las dos mitades (la devolución no cuenta). Se busca λ tal que ese valor iguale el p\_under de-vig.

Comprobación con la tabla de las instrucciones: λ = 2.6 → U2.5 51.8, U3.5 73.6, U4.5 87.7 (tabla: 52/74/88).

### 7.3 Precios ejecutables en Kalshi

El libro trae bids de Sí y de No. Para comprar el No: ask\_No = 100 − mejor bid\_Sí; bid\_No = mejor bid\_No; spread = ask\_No − bid\_No. El precio ejecutable para un tamaño es el ask medio ponderado recorriendo los niveles hasta cubrir los contratos pedidos, no el último cruce. Si el tamaño en el mejor ask es menor que el 50 % de los contratos del stake, se marca `poco_volumen`.

### 7.4 Comisión

```latex
\text{fee}_{taker}(P) = 0.07 \cdot P \cdot (1-P) \qquad \text{fee}_{maker}(P) \approx \tfrac{1}{4}\,\text{fee}_{taker}(P)
```

Por contrato, en dólares. Kalshi redondea la comisión total de cada orden hacia arriba al centavo: fee\_orden = ceil(100 × contratos × fee(P)) / 100. Confirmar en el spike con el [fee schedule oficial](https://kalshi.com/docs/kalshi-fee-schedule.pdf) si los mercados de fútbol cobran maker; si no lo cobran, fee\_maker = 0. Referencia taker: 50¢ → 1.75¢, 70¢ → 1.47¢, 80¢ → 1.12¢, 90¢ → 0.63¢.

### 7.5 Edge neto y ruta más barata

```latex
\text{edge} = p_{final} - \left(P + \text{fee}(P)\right)
```

Apostable si edge ≥ 0.02. Para "X no gana" se calculan dos rutas y se elige la de menor coste:

- Ruta A, No directo: coste = P\_No + fee(P\_No).
- Ruta B, Sí empate + Sí rival: coste = P\_empate + fee(P\_empate) + P\_rival + fee(P\_rival). Pagan lo mismo (1 $ si X no gana), así que el edge es p\_final − coste.

Para unders el contrato es el No en "¿Más de N goles?" (o el Sí del under si Kalshi lo lista así).

### 7.6 Ajuste manual

p\_final = p\_justa + ajuste. Reglas: |ajuste| ≤ 5 puntos; solo con motivo de texto; solo si la noticia es posterior a `pinnacle_last_update` de la toma usada. Si Marcos pide más de 5, la pierna pasa a `descartado` con motivo "el mercado sabe algo". El sistema nunca propone ajustes.

### 7.7 Orden recomendada y "no pagar más de"

1. Si edge taker al ask ≥ +2 y el spread < 2¢ → **mercado** al ask.
2. Si el spread ≥ 2¢ → **límite** a bid + 1¢, siempre que edge(bid + 1, fee maker) ≥ +2. Si no, no hay orden.
3. Excepción "edge que se cierra": en la ventana de alineaciones, si Pinnacle se movió ≥ 2 puntos desde la toma anterior y Kalshi no (ask del mismo lado movido < 1¢), se recomienda **mercado** aunque el spread sea ≥ 2¢, siempre que el edge taker al ask sea ≥ +2.
4. Si la suma de los asks de Sí del 1X2 (local + empate + visitante) supera 105¢ → flag `libro_caro` y solo límite.
5. **No pagar más de** = el mayor precio entero en centavos con edge ≥ +2. Se calculan dos: con fee taker (si cruzas el spread) y con fee maker (si tu orden límite queda en el libro).
6. A menos de 10 min del inicio no se emite ninguna orden nueva. Una orden no ejecutada no se sube: la siguiente alerta respeta el mismo tope.

### 7.8 Stake (⅛ Kelly con topes)

```latex
f = \frac{p_{final} - c}{1 - c}, \quad c = P + \text{fee}(P) \qquad \text{stake\%} = \min\left(\tfrac{f}{8},\ 1.5\%\right) \times m
```

- m = 0.5 si hay flag `sin_confirmar` o `fuente_no_sharp` (una sola vez, no 0.25 si hay dos); si no, m = 1.
- Después de m: recortar al espacio libre del partido (3 % menos lo ya abierto en ese partido, piernas correlacionadas incluidas) y del día (8 % menos lo abierto ese día). Si queda menos de 0.1 %, no hay apuesta.
- stake\_usd = stake% × bankroll de la semana (balance del lunes). Contratos = floor(stake\_usd / c).
- Bankroll en pausa (caída ≥ 20 % desde el máximo) → stake 0 y aviso "pausa activa, revisar registro".

### 7.9 Combos (solo como excepción, fase 2)

Solo si Marcos introduce el precio real del combo. Piernas independientes: precio justo = producto de p\_final. Dos piernas del mismo partido: repartir λ en λ\_local + λ\_visitante = λ tal que Poisson independiente reproduzca p\_local y p\_visitante (mínimos cuadrados), y sumar en una rejilla 0–10 × 0–10 la probabilidad conjunta (por ejemplo, local no gana y total ≤ 3). Combo con valor solo si precio real ≤ precio justo y cada pierna cumple los requisitos de la segura o la arriesgada. Stake máx. 0.5 % (segura) o 0.25 % (arriesgada). Si no: "Hoy los combos no tienen valor; apuesta los singles".

### 7.10 CLV y revisiones

- **Cierre Kalshi** = punto medio de bid y ask del mismo lado en la última toma antes del inicio (T−1 min); si el spread es > 4¢, se usa el último precio cruzado y se marca.
- **CLV Kalshi** (métrica principal, en centavos) = cierre Kalshi − precio medio pagado.
- **CLV sharp** (secundaria, en puntos) = 100 × p\_justa de cierre Pinnacle − (precio pagado + comisión).
- Revisión: a las 100 apuestas, si el CLV medio ≤ 0 → stakes × 0.5 y aviso de revisión. A las 200, si sigue ≤ 0 → aviso "parar" y el escáner deja de enviar alertas "apostar". CLV > 0 con P/L negativo no cambia nada.

## 8. Flujos y calendario de ejecución

Cada partido recorre cuatro momentos fijos (barrido, día antes, alineaciones, cierre) y cada pierna vive en una máquina de estados que impide alertas sin edge o fuera de hora. Horas mostradas en ET.

### 8.1 Línea de tiempo de un partido

1. **Barrido (lunes y jueves).** Calendario de la semana, emparejado, primer precio justo y primer edge. Si ya hay edge ≥ +2 → alerta con orden límite.
2. **Día antes (T−24 h a T−18 h).** Nueva toma de la liga. Se recalculan todas las piernas. Edge ≥ +2 → alerta "apostar" (orden límite si spread ≥ 2¢). Edge entre −1 y +2 → lista de vigilancia. Se recuerda revisar bajas.
3. **Recordatorio (T−75 min).** Mensaje "Salen alineaciones de A–B; revisa bajas y rotación" para cada partido con candidato abierto o en vigilancia.
4. **Ventana de alineaciones (T−75 y T−62 min).** Dos tomas Pinnacle de la liga; libro Kalshi cada 1–2 min de T−75 a T−10. Si Pinnacle se movió y Kalshi no, se aplica la regla 7.7.3 (mercado). Marcos puede registrar un ajuste con `/ajuste`.
5. **Corte (T−10 min).** Candidatos en vigilancia o alertados pasan a `caducado`. No hay alertas nuevas.
6. **Cierre (T−5 y T−1 min, fase 2).** Toma Pinnacle del mercado apostado (1 crédito) y libro Kalshi para el precio de cierre.
7. **Liquidación (fase 2).** Tras el settlement en Kalshi: resultado, P/L y CLV en el registro.

### 8.2 Estados de un candidato

&#91;embedded content: estados de un candidato · 6 estados, 1 decisión\]

Una pierna puede subir de vigilancia a apostar con cualquier toma nueva, pero solo se alerta una vez por combinación de estado y precio recomendado. El edge que decide el estado es el mejor de los dos: al ask con fee taker, o a bid + 1¢ con fee maker cuando el spread es ≥ 2¢.

### 8.3 Ciclo de evaluación (cada toma)

1. Validar emparejado (`match_link` aceptable) y frescura (RNF-04). Si falla → alerta de revisión, no de apuesta.
2. Validar contrato: solo 90 minutos; si es eliminatoria, añadir aviso de prórroga.
3. De-vig y λ (7.1, 7.2) → `fair_price`.
4. Aplicar el ajuste manual vigente, si existe (7.6).
5. Para cada pierna: precio ejecutable, rutas, comisión, edge (7.3–7.5).
6. Orden y "no pagar más de" (7.7).
7. Stake con topes (7.8), teniendo en cuenta lo ya apostado ese partido y ese día.
8. Transición de estado y, si toca, alerta.

### 8.4 Formato de la alerta Telegram

```markdown
🎯 APOSTAR — Chelsea no gana (No en ¿Ganará Chelsea?)
Chelsea–Liverpool · Premier · sáb 5 dic 07:30 ET
Precio justo: 72.5 % (Pinnacle de-vig, toma 4 dic 13:02 ET)
Ajuste: 0 · Prob final: 72.5 %
Kalshi No: bid 66¢ / ask 70¢ · spread 4¢ · vol 24 h 18.400
Ruta: No directo (71.5¢ al ask) más barata que empate+Liverpool (74.0¢)
Orden: LÍMITE a 67¢ · edge neto +5.1
No pagar más de: 70¢ con límite / 68¢ cruzando el spread
Stake: 1.5 % = $30 → 44 contratos
Flags: ninguno
/apostado 17 44 67   /descartar 17
```

Tipos: **APOSTAR**, **VIGILAR** (entra en vigilancia, sin stake), **REVISAR** (emparejado dudoso, cuota stale, prórroga), **RECORDATORIO** (alineaciones), **PAUSA** (bankroll), **REVISIÓN** (100/200 apuestas).

### 8.5 Comandos de Telegram

| Comando | Qué hace |
| --- | --- |
| `/apostado <id> <contratos> <precio> [limite\|mercado]` | Crea la `bet` con lo realmente ejecutado; recalcula la exposición |
| `/ajuste <id> <±puntos> <motivo>` | Guarda el ajuste (máx. ±5) y recalcula la pierna al momento |
| `/sinconfirmar <id>` | Marca datos importantes sin confirmar → stake × 0.5 |
| `/descartar <id> <motivo>` | Pasa la pierna a descartado |
| `/alias <nombre_kalshi> = <canónico>` | Añade un alias y reintenta el emparejado |
| `/bankroll <usd>` | Fija el balance actual (y el máximo si lo supera) |
| `/hoy` | Candidatos, apuestas abiertas y exposición del día |
| `/creditos` | Créditos restantes de The Odds API |

## 9. Simulaciones paso a paso

Seis casos con números calculados con las fórmulas de la sección 7; sirven como tests de extremo a extremo. Las cuotas y precios son **inventados para el ejemplo**, no son datos reales. Bankroll de ejemplo: $2,000. Horas en ET. "Edge" = edge neto en puntos.

### 9.1 Partido completo: Chelsea–Liverpool (Premier, sáb 5 dic 07:30 ET)

**Paso 1. Ingesta (vie 4 dic 13:02 ET, toma "día antes", 2 créditos para toda la Premier).**

| Fuente | Dato |
| --- | --- |
| Pinnacle `h2h` | Chelsea 3.55 · empate 3.95 · Liverpool 2.05 |
| Pinnacle `totals` | línea 2.5: over 1.83 · under 2.07 |
| Kalshi ¿Ganará Chelsea? | Sí bid 30 / ask 34 → No bid 66 / ask 70 (spread 4¢) |
| Kalshi empate / Liverpool | Sí ask 23¢ / Sí ask 48¢ |
| Kalshi ¿Más de 2.5 / 3.5 / 4.5? | No ask 48¢ / No bid 69, ask 72 / No ask 87¢ |

**Paso 2. Emparejado.** "Chelsea" y "Liverpool" existen en `team_alias` para ambas fuentes; hora idéntica → `confidence = exact`. Liga regular: sin aviso de prórroga.

**Paso 3. De-vig.** Overround 1X2 = 1/3.55 + 1/3.95 + 1/2.05 = 1.0227. p = 27.54 % / 24.76 % / 47.70 %. **Chelsea no gana = 72.46 %.** Totales: overround 1.0295, p\_under2.5 = 46.92 %.

**Paso 4. Poisson.** Bisección: λ = 2.801. U2.5 = 46.92 %, **U3.5 = 69.17 %**, **U4.5 = 84.75 %**.

**Paso 5. Edge por pierna (sin ajuste manual).**

| Pierna | Mejor ruta y coste | Edge al ask (taker) | Edge con límite (bid+1, maker) | Estado |
| --- | --- | --- | --- | --- |
| Chelsea no gana | No directo: 70 + 1.47 = 71.47¢ (ruta B: 24.24 + 49.75 = 73.99¢) | +0.99 | 67¢ + 0.38 = 67.38 → **+5.08** | apostar (límite) |
| Under 2.5 | 48 + 1.75 = 49.75¢ | −2.83 | — | descartado |
| Under 3.5 | 72 + 1.41 = 73.41¢ | −4.24 | 70¢ + 0.37 → −1.20 | descartado |
| Under 4.5 | 87 + 0.79 = 87.79¢ | −3.04 | — | descartado |

Suma de asks Sí del 1X2 = 34 + 23 + 48 = 105¢: en el límite, sin flag `libro_caro` (el umbral es > 105).

**Paso 6. Orden.** Spread 4¢ ≥ 2 → límite a 66 + 1 = **67¢**. No pagar más de: **70¢ con límite** (edge +2.09; a 71¢ sería +1.09) y **68¢ cruzando el spread** (edge +2.93; a 69¢, +1.96).

**Paso 7. Stake.** c = 0.6738 → f = (0.7246 − 0.6738) / (1 − 0.6738) = 15.54 % → ⅛ = 1.94 % → tope **1.5 % = $30** → floor(30 / 0.6738) = **44 contratos**. Partido: 1.5 % de 3 %. Día: 1.5 % de 8 %.

**Paso 8. Alerta.** Se envía el mensaje de la sección 8.4. Estado → `alertado`.

**Paso 9. Ejecución manual.** Marcos pone la orden límite en Kalshi; se ejecuta de madrugada. Escribe `/apostado 17 44 67 limite`. Coste 44 × 0.67 = $29.48 + comisión maker ceil(0.17) = $0.18. Estado → `apostado`.

**Paso 10. Ventana de alineaciones (sáb 06:15 y 06:28 ET).** Recordatorio a las 06:15. Pinnacle pasa a 3.70 / 3.95 / 1.98 → Chelsea no gana = 73.72 %. Kalshi No ask = 72¢ → edge taker +0.31. Sin alerta nueva: la subida ya la teníamos al 67¢.

**Paso 11. Cierre (T−1 = 07:29 ET, fase 2).** Kalshi No bid 71 / ask 73 → cierre = 72¢. **CLV Kalshi = 72 − 67 = +5¢.** CLV sharp = 73.72 − 67.38 = +6.3 puntos.

**Paso 12. Liquidación.** Final 1–1 → el No paga $1 × 44 = $44. P/L = 44 − 29.48 − 0.18 = **+$14.34**.

**Línea del registro**

| Fecha | Partido | Pick | Tipo | Prob justa (fuente, hora) | Ajuste | Prob final | Precio pagado | Orden | Comisión | Stake | Cierre | CLV | Resultado |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 05/12 | Chelsea–Liverpool | Chelsea no gana | Single | 72.46 % (Pinnacle, 04/12 13:02 ET) | 0 | 72.46 % | 67¢ × 44 | Límite | $0.18 | 1.5 % | 72¢ | +5¢ | Gana, +$14.34 |

### 9.2 Ventana de alineaciones: Tottenham–Arsenal (dom 6 dic 11:30 ET)

El caso que justifica la herramienta: Pinnacle reacciona a la alineación y Kalshi no.

| Momento | Pinnacle 1X2 | Arsenal no gana justo | Kalshi No (bid / ask) | Edge taker | Edge límite | Resultado |
| --- | --- | --- | --- | --- | --- | --- |
| Sáb 11:30 (día antes) | 3.90 / 3.70 / 1.98 | 51.05 % | 48 / 50 | −0.70 | 49¢ → +1.61 | VIGILAR (sin orden) |
| Dom 10:15 (T−75) | 3.60 / 3.60 / 2.12 | **54.08 %** (+3.03) | 48 / 50 (sin cambio) | **+2.33** | — | APOSTAR a mercado (regla 7.7.3) |

- **Por qué mercado y no límite:** Pinnacle se movió ≥ 2 puntos y Kalshi < 1¢; el edge se cerrará en minutos.
- **No pagar más de 50¢** (a 51¢ el edge es +1.33).
- **Stake:** f = (0.5408 − 0.5175) / 0.4825 = 4.83 % → ⅛ = **0.60 % = $12.08** → 23 contratos.
- **Liquidez:** el ask de 50¢ solo tiene 15 contratos → flag `poco_volumen`. La alerta dice "compra 15 a 50¢; no subas a 51¢". Marcos compra 15: coste $7.50 + comisión taker ceil(0.26) = $0.27.
- Si a las 10:28 (T−62) Kalshi ya mostrara No ask 53¢, el candidato vuelve a `vigilancia` y no se alerta de nuevo.

### 9.3 Línea asiática, U3.5 con edge y U4.5 caro (Bundesliga)

Dortmund–Schalke, sáb 5 dic. Pinnacle `totals` solo trae la línea **2.75**: over 1.98 / under 1.92.

1. De-vig: overround 1.0259; p\_under2.75 = 50.77 %.
2. λ por el método asiático (7.2): **λ = 2.878** → U2.5 45.10 %, U3.5 **67.44 %**, U4.5 **83.53 %**.
3. U4.5: Kalshi No ask 88¢ → 88 + 0.74 = 88.74 → edge **−5.21** → descartado (la regla "U4.5 a 88¢ o más casi nunca tiene edge" sale sola del cálculo).
4. U3.5: Kalshi No bid 63 / ask 66 (spread 3¢). Taker a 66: −0.13. Límite a 64: 64 + 0.40 = 64.40 → **+3.04** → apostar con límite. No pagar más de **65¢ con límite** (+2.04) y **63¢ cruzando** (+2.81).
5. Marcos sabe que el central titular de Dortmund es duda y responde `/sinconfirmar 23` → m = 0.5.
6. Stake: f = 8.53 % → ⅛ = 1.07 % → × 0.5 = **0.53 % = $10.66** → 16 contratos a 64¢.
7. La alerta lleva el aviso de Bundesliga del registro de criterios (presión alta), pero no cambia la probabilidad: eso solo lo hace un `/ajuste`.

### 9.4 Topes de exposición en un sábado cargado

| Orden | Candidato | Stake calculado | Abierto antes (partido / día) | Stake final | Motivo |
| --- | --- | --- | --- | --- | --- |
| 1 | Chelsea no gana | 1.50 % | 0 / 0 | 1.50 % | — |
| 2 | Under 3.5 Chelsea–Liverpool (si tuviera edge) | 1.50 % | 1.50 / 1.50 | 1.50 % | Partido llega a 3 % justo |
| 3 | Tercera pierna del mismo partido | 1.00 % | 3.00 / 3.00 | 0 | Máx. 3 % y máx. 2 piernas por partido |
| 4 | Dortmund–Schalke U3.5 | 0.53 % | 0 / 3.00 | 0.53 % | — |
| 5 … 8 | Cuatro singles más de 1.2 % | 4.80 % | — / 3.53 | 1.2 + 1.2 + 1.2 + 0.87 % | El cuarto se recorta al 8 % diario |
| 9 | Otro single de 1.0 % | 1.00 % | — / 8.00 | 0 | Tope diario alcanzado: alerta VIGILAR con "tope diario" |

### 9.5 Emparejado que falla

| Kalshi | The Odds API | Diferencia de hora | Resultado |
| --- | --- | --- | --- |
| Man City | Manchester City | 0 min | Alias existe → `alias`, se evalúa |
| Atlético | Atletico Madrid | 0 min | Sin alias, similitud alta → `fuzzy` → REVISAR: "¿Atlético = Atletico Madrid? /alias Atlético = Atletico Madrid" |
| Inter | Inter Milan | 0 min | Igual que arriba; tras `/alias` se evalúa en la siguiente toma |
| PSG | Paris Saint Germain | 120 min | Alias existe pero la hora no cuadra (¿aplazado?) → REVISAR, sin alerta de apuesta |
| Bayern | Bayern Munich (Copa) | — | Competición fuera de alcance → se ignora |

Regla: un emparejado `fuzzy` sin confirmar nunca produce APOSTAR, aunque el edge sea grande. Un edge enorme con emparejado dudoso es casi siempre un error de emparejado.

### 9.6 Bankroll y revisiones

- **Pausa:** máximo histórico $2,300; balance actual $1,840 → caída del 20.0 % → `paused = true`. Alerta PAUSA; las siguientes piernas con edge salen como VIGILAR con stake 0 hasta que Marcos revise y reactive con `/bankroll`.
- **Recálculo semanal:** el lunes el balance es $2,150 → todos los stakes de la semana usan $2,150, aunque el balance cambie el miércoles.
- **Revisión a 100 apuestas:** CLV medio = −0.4¢ → alerta REVISIÓN y fracción de Kelly de ⅛ a 1/16. A las 200, si sigue ≤ 0 → alerta "parar" y no más APOSTAR.
- **Varianza:** CLV medio +1.8¢ con P/L −$60 a las 100 apuestas → no se cambia nada.

### 9.7 Casos de prueba mínimos (resumen)

| Entrada | Salida esperada |
| --- | --- |
| `h2h` 3.55 / 3.95 / 2.05 | p\_local 27.54 %, no gana local 72.46 % |
| `totals` 2.5 over 1.83 / under 2.07 | λ 2.801; U3.5 69.17 %; U4.5 84.75 % |
| `totals` 2.75 over 1.98 / under 1.92 | λ 2.878; U3.5 67.44 %; U4.5 83.53 % |
| fee taker a 70¢ / 50¢ / 90¢ | 1.47¢ / 1.75¢ / 0.63¢ |
| p 72.46 %, No bid 66 / ask 70 | Límite 67¢, edge +5.08, no pagar más de 70¢ (límite) / 68¢ (taker) |
| p 72.46 %, c 67.38¢, bankroll $2,000 | 1.5 % (tope), $30, 44 contratos |
| p 54.08 %, ask 50¢, Pinnacle +3.03, Kalshi sin cambio | Mercado, edge +2.33, 0.60 % |
| Ajuste pedido de +6 | Pierna descartada |
| T−9 min con edge +4 | Sin alerta (corte de 10 min) |

## 10. Emparejado, riesgos, spike y plan por fases

El mayor riesgo técnico es emparejar mal un partido entre Kalshi y The Odds API; por eso el primer entregable es un spike que valide ambas APIs y construya la tabla de alias antes de escribir el escáner.

### 10.1 Emparejado de equipos (riesgo principal)

1. **Normalizar** cada nombre: minúsculas, sin acentos, sin puntuación, sin sufijos comunes (`fc`, `cf`, `afc`, `sc`, `ac`, `ssc`, `1.`, `as`).
2. **Buscar en `team_alias`** por (`source`, nombre normalizado) → nombre canónico. La tabla arranca con los 96 equipos de las 5 ligas más los de Champions de fuera de ellas, cargada en el spike.
3. **Emparejar el partido** por (liga, local canónico, visitante canónico) y hora de inicio con diferencia ≤ 15 min. Comprobar también el orden local/visitante: si sale invertido, es un error y no se empareja.
4. **Sin alias:** similitud de cadenas (p. ej. token-sort ratio ≥ 90) solo para *sugerir*; `confidence = fuzzy` y alerta REVISAR con el comando `/alias` listo para copiar.
5. **Un partido Kalshi sin pareja** en la toma de Odds API (o al revés) → se registra y se reporta en el resumen diario, nunca se rellena.

### 10.2 Riesgos

| Riesgo | Impacto | Mitigación |
| --- | --- | --- |
| Emparejado erróneo | Apuesta con un edge falso | Reglas 10.1; `fuzzy` nunca alerta APOSTAR; edge > +10 se marca como sospechoso y pasa a REVISAR |
| Pinnacle con retraso vía The Odds API | Edge que ya no existe | `last_update` + regla de frescura RNF-04; precio máximo en cada alerta |
| Créditos agotados a mitad de mes | Sin precio justo en la ventana clave | Presupuesto 5.3, reserva mínima de 40, prioridad a alineaciones; plan de $30 si el CLV lo justifica |
| Contrato Kalshi distinto (prórroga, anulaciones) | Comparar contratos que no son iguales | Guardar y revisar el texto de reglas (`rules_text_hash`); `counts_extra_time` bloquea |
| Libro fino en ligas pequeñas | Precio no ejecutable para el tamaño | Precio ponderado por profundidad, flag `poco_volumen`, no perseguir |
| Comisión maker distinta de ¼ o redondeo | Edge mal calculado | Validar en el spike con una orden real pequeña; valores en configuración |
| Asks del No derivados mal | Precios invertidos | Test con un libro real: ask\_No = 100 − bid\_Sí |
| Hipótesis de que Kalshi va detrás de Pinnacle es falsa | Sin edge real | Medir CLV desde el día 1; reglas de revisión a 100/200 apuestas |
| Fallo de la herramienta en la ventana | Oportunidad perdida | Reintentos, alerta "fallo de toma", Marcos puede revisar a mano |

### 10.3 Spike inicial (antes de la fase 1)

Objetivo: responder estas preguntas con datos reales y guardar las respuestas en un `SPIKE.md` del repo.

- [ ] The Odds API: ¿las 6 claves de liga devuelven Pinnacle en `h2h` y `totals`? ¿Qué líneas de totales trae (2.5, asiáticas)? ¿Cuánto restan las llamadas según `x-requests-used`?
- [ ] The Odds API: ¿con qué retraso llega `last_update` de Pinnacle frente a la hora de la toma?
- [ ] Kalshi: ¿qué series y tickers tienen los partidos de cada liga (ganador, empate, totales)? ¿Qué líneas de totales existen?
- [ ] Kalshi: ¿las reglas cuentan solo 90 minutos + añadido? ¿Qué pasa en eliminatorias de Champions?
- [ ] Kalshi: formato del libro de órdenes (bids Sí / No), límites de peticiones y si la lectura funciona sin autenticación.
- [ ] Kalshi: comisión real taker y maker en fútbol y redondeo, con una orden de 1 contrato.
- [ ] Emparejado: listar los nombres de equipos de ambas fuentes para una jornada completa y cargar `team_alias`.
- [ ] Telegram: bot privado enviando un mensaje de prueba.

### 10.4 Plan por fases

&#91;embedded content: plan por fases · 4 fases, 3 puertas, sin fechas\]

Las fases no tienen fechas: cada una empieza cuando la anterior pasa su puerta.

| Fase | Entregable | Criterio para pasar |
| --- | --- | --- |
| Spike | `SPIKE.md` con las respuestas de 10.3, tabla de alias cargada | Las 8 preguntas respondidas; emparejado del 100 % de una jornada real |
| Fase 1 | RF-01 a RF-17 | Tests de 9.7 en verde; 2 semanas en real sin alertas con cálculos erróneos ni emparejados falsos; ≤ 500 créditos/mes |
| Fase 2 | RF-18 a RF-22 | CLV rellenado solo en ≥ 95 % de las apuestas durante 2 semanas |
| Fase 3 | RF-23 | Solo si el CLV medio es > 0 tras 100 apuestas; ninguna orden sin "Sí" explícito |

**Preguntas abiertas para Marcos:** bankroll inicial dedicado; si quiere la hora en ET o en otra zona; dónde alojar el proceso (su máquina, un VPS de $5 o un servicio gratuito).

**Posibles mejoras futuras (fuera de este alcance):** añadir Polymarket US como segunda casa de ejecución, solo cuando el sistema funcione en Kalshi y el CLV sea positivo.

### Fuentes

Reglas: archivos del proyecto `instrucciones-v3.txt`, `propuesta-singles-v3.md` y `simulacion-semana-30nov-6dic.md`. Investigación previa: [Investigación: bases existentes y acceso a cuotas Pinnacle](https://claude.ai/artifact/25vgG3fhRHDCVCaJ4MBX1y). APIs: [The Odds API, guía v4](https://the-odds-api.com/liveapi/guides/v4/), [lista de casas](https://the-odds-api.com/sports-odds-data/bookmaker-apis.html), [fee schedule de Kalshi](https://kalshi.com/docs/kalshi-fee-schedule.pdf). Referencia opcional: [penaltyblog](https://github.com/martineastwood/penaltyblog) (MIT).
