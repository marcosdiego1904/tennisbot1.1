# SPIKE — respuestas con datos reales (spec 10.3)

Estado: **parcial**. La parte pública de Kalshi se respondió el 30 nov 2026 con llamadas de solo lectura (sin clave, sin coste).
Falta lo que necesita `ODDS_API_KEY`, el bot de Telegram y una orden real.
Leyenda: ✅ respondido · 🟡 respondido en parte · ⬜ pendiente.

---

## 1. ⬜ The Odds API: ¿las 6 claves devuelven Pinnacle en `h2h` y `totals`? ¿Qué líneas de totales? ¿Cuánto restan las llamadas?
- Claves a probar: `soccer_epl`, `soccer_spain_la_liga`, `soccer_italy_serie_a`, `soccer_germany_bundesliga`, `soccer_france_ligue_one`, `soccer_uefa_champs_league`.
- Resultado: _pendiente_
- Líneas de totales de Pinnacle vistas (2.5 / 2.25 / 2.75 / 3.0 …): _pendiente_
- `x-requests-used` antes / después de `/odds` con `h2h,totals`: _pendiente_ (esperado: 2 por liga)

## 2. ⬜ The Odds API: retraso de `last_update` de Pinnacle frente a la hora de la toma
- Medir `taken_at − last_update` (market y bookmaker) en todas las filas: mediana, p90, máximo.
- ¿`last_update` cambia aunque la cuota no cambie? (decide ACL-20): _pendiente_

## 3. ✅ Kalshi: series y tickers por liga; líneas de totales
- 1X2: `KXEPLGAME`, `KXLALIGAGAME`, `KXSERIEAGAME`, `KXBUNDESLIGAGAME`, `KXLIGUE1GAME`, `KXUCLGAME`.
  Un evento por partido con 3 mercados: `-{LOCAL}`, `-{VISITANTE}`, `-TIE`.
- Totales: `KXEPLTOTAL`, `KXLALIGATOTAL`, `KXSERIEATOTAL`, `KXBUNDESLIGATOTAL`, `KXLIGUE1TOTAL`, `KXUCLTOTAL`.
  Un mercado por línea **0.5, 1.5, 2.5, 3.5, 4.5, 5.5** ("Will over N.5 goals be scored?"); under = comprar No.
  El 30 nov, `KXSERIEATOTAL` y `KXUCLTOTAL` no tenían mercados abiertos (los totales se abren más tarde que el 1X2).
- Ambos eventos comparten sufijo (`KXEPLGAME-26DEC06TOTARS` ↔ `KXEPLTOTAL-26DEC06TOTARS`).
- Detalle y códigos de equipo: `docs/APIS.md §1`.
- 1 dic: Serie A ya tiene totales abiertos (10 de 20 partidos); Champions aún no. Verificado en vivo: 126 eventos de las 6 ligas se agrupan sin errores y todos sus códigos de equipo tienen alias en `data/aliases.csv`.

## 4. ✅ Kalshi: ¿reglas de 90 minutos? ¿Eliminatorias de Champions?
- `rules_primary` de 1X2 y totales de las 6 ligas, incluida Champions: *"after 90 minutes plus stoppage time (does not include extra time or penalties)"*.
- Cancelación o aplazamiento > 48 h → liquida a "fair price".
- ⬜ Pendiente: revisar el texto de un partido de eliminatoria de Champions cuando exista (febrero).

## 5. ✅ Kalshi: formato del libro, límites, lectura sin autenticación
- Lectura sin autenticación: sí (200 sin firma en `/series`, `/events`, `/markets`, `/orderbook`).
- Libro: `orderbook_fp.yes_dollars` / `no_dollars`, `[[precio_dólares, cantidad], …]`, solo bids, ascendente. ask_No = 100 − mejor bid_Sí.
- Precios en dólares como texto (`"0.5500"`), tamaños con decimales (`_fp`). **No** existen ya `yes_bid` / `last_price` enteros.
- Límites en `/orderbook`: `x-ratelimit-limit 600`, `x-ratelimit-cost 10`, `x-ratelimit-reset` (s).
- Hora de inicio: `close_time − 48 h` (coincide en todos los partidos vistos). `occurrence_datetime` no sirve (+3 h / +4 h).
- ⬜ Pendiente: confirmar `close_time − 48 h` contra `commence_time` de The Odds API en una jornada completa.

## 6. 🟡 Kalshi: comisión real taker y maker en fútbol y redondeo
- Según `GET /series/{t}`: 1X2 `fee_type = quadratic_with_maker_fees`; totales `fee_type = quadratic` (sin comisión maker). `fee_multiplier = 1`.
- ⬜ Pendiente (Marcos, a mano): 1 contrato límite que quede en el libro en un 1X2 → comisión cobrada: ___ ; 1 contrato a mercado en un total → comisión cobrada: ___ ; ¿redondeo al centavo hacia arriba por orden? ___

## 7. ⬜ Emparejado: nombres de ambas fuentes de una jornada completa y carga de `team_alias`
- Lado Kalshi: listado en `docs/APIS.md §1.9` (30 nov).
- Lado The Odds API: _pendiente_
- `data/aliases.csv` construido: _pendiente_ · Jornada emparejada al 100 %: _pendiente_
- ¿Orden local/visitante igual en ambas fuentes?: _pendiente_

## 8. ⬜ Telegram: bot privado enviando un mensaje de prueba
- Bot creado: _pendiente_ · chat id: (no apuntar aquí; va en variable de entorno) · Mensaje recibido: _pendiente_ · Ignora otro chat: _pendiente_
