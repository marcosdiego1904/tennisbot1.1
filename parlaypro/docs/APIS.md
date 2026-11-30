# APIs: lo verificado y lo que falta

Fuentes de datos de ParlayPro. La parte de Kalshi se verificó con llamadas públicas reales el **30 nov 2026**;
The Odds API y Telegram se documentan desde sus guías y quedan para el spike.

---

## 1. Kalshi Trade API v2

- Base: `https://api.elections.kalshi.com/trade-api/v2` (la misma que usa el bot de tenis; variable `KALSHI_BASE_URL`).
- **Lectura sin autenticación**: `/series`, `/series/{t}`, `/events/{t}`, `/markets`, `/markets/{t}/orderbook`,
  `/search/filters_by_sport` respondieron 200 sin cabeceras de firma. En las fases 1–2 **no se firma nada**.
- Fase 3 (órdenes): firma RSA-PSS SHA256 de `{timestamp_ms}{METHOD}{/trade-api/v2/path sin query}`, cabeceras
  `KALSHI-ACCESS-KEY`, `KALSHI-ACCESS-SIGNATURE`, `KALSHI-ACCESS-TIMESTAMP`. Implementación de referencia en
  `app/kalshi_client.py` (`_sign_request`, `_auth_headers`) de la raíz: **copiar, no importar**.

### 1.1 Descubrimiento
`GET /search/filters_by_sport` → `filters_by_sports["Soccer"]["competitions"]` incluye `EPL`, `La Liga`, `Serie A`,
`Bundesliga`, `Ligue 1`, `Champions League`, todas con scope `Games`.
`GET /series?category=Sports&tags=Soccer` → 1616 series de fútbol. No hace falta descubrir en runtime: las series
van en configuración (ACL-01). El descubrimiento solo se usa en el script del spike.

### 1.2 Series de las 6 ligas

| Liga | 1X2 | Totales | `fee_type` 1X2 | `fee_type` totales |
| --- | --- | --- | --- | --- |
| Premier | `KXEPLGAME` (30 eventos abiertos) | `KXEPLTOTAL` (20) | `quadratic_with_maker_fees` | `quadratic` |
| LaLiga | `KXLALIGAGAME` (24) | `KXLALIGATOTAL` (13) | `quadratic_with_maker_fees` | `quadratic` |
| Serie A | `KXSERIEAGAME` (21) | `KXSERIEATOTAL` (0) | `quadratic_with_maker_fees` | `quadratic` |
| Bundesliga | `KXBUNDESLIGAGAME` (18) | `KXBUNDESLIGATOTAL` (9) | `quadratic_with_maker_fees` | `quadratic` |
| Ligue 1 | `KXLIGUE1GAME` (17) | `KXLIGUE1TOTAL` (9) | `quadratic_with_maker_fees` | `quadratic` |
| Champions | `KXUCLGAME` (18) | `KXUCLTOTAL` (0) | `quadratic_with_maker_fees` | `quadratic` |

Todas con `fee_multiplier = 1`. Los totales suelen abrirse más tarde que el 1X2 (menos eventos abiertos).
Series cercanas que **no** son nuestras y hay que ignorar: `…SPREAD`, `…1H…`, `…2H…`, `…BTTS`, `…TEAMTOTAL`, `…SCORE`,
`…CORNERS`, `…GOAL`, `…ADVANCE`, `KXUCLWGAME` (femenina), `KXBUNDESLIGAWGAME`, `KXAUTBUNDESGAME` (Austria), etc.

### 1.3 Forma de un evento y sus mercados

`GET /events/KXEPLGAME-26DEC06TOTARS?with_nested_markets=true` (o `GET /markets?event_ticker=...`):

```json
{"event_ticker": "KXEPLGAME-26DEC06TOTARS", "series_ticker": "KXEPLGAME",
 "title": "Tottenham vs Arsenal", "sub_title": "TOT vs ARS (Dec 6)",
 "mutually_exclusive": true,
 "product_metadata": {"competition": "EPL", "competition_scope": "Game"}}
```

Mercados del evento 1X2 (uno por resultado, `market_type: "binary"`):

| ticker | yes_sub_title | yes_bid | yes_ask | no_bid | no_ask | yes_ask_size_fp | volume_24h_fp |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `KXEPLGAME-26DEC06TOTARS-TOT` | Tottenham | 0.2500 | 0.2600 | 0.7400 | 0.7500 | 3791.82 | 524.66 |
| `KXEPLGAME-26DEC06TOTARS-ARS` | Arsenal | 0.4700 | 0.4800 | 0.5200 | 0.5300 | 26365.80 | 532.10 |
| `KXEPLGAME-26DEC06TOTARS-TIE` | Tie | 0.2700 | 0.2800 | 0.7200 | 0.7300 | 27326.54 | 366.00 |

(columnas abreviadas: los campos reales son `yes_bid_dollars`, `yes_ask_dollars`, `no_bid_dollars`, `no_ask_dollars`.)

Campos de un mercado (lista completa observada):
`can_close_early, close_time, created_time, custom_strike, early_close_condition, event_ticker, exchange_index,
expected_expiration_time, expiration_value, floor_strike (totales), last_price_dollars, latest_expiration_time,
market_type, no_ask_dollars, no_bid_dollars, no_sub_title, notional_value_dollars, occurrence_datetime, open_interest_fp,
open_time, previous_price_dollars, previous_yes_ask_dollars, previous_yes_bid_dollars, price_level_structure,
price_ranges, result, rules_primary, rules_secondary, settlement_bounds_type, settlement_timer_seconds, status,
strike_type, ticker, title, updated_time, volume_24h_fp, volume_fp, yes_ask_dollars, yes_ask_size_fp, yes_bid_dollars,
yes_bid_size_fp, yes_sub_title`.

- `status` de un mercado abierto: `"active"` (el filtro de query sigue siendo `status=open`).
- `price_level_structure: "linear_cent"`, `price_ranges: [{start: 0, end: 1, step: 0.01}]` → precios en centavos enteros.
- `custom_strike: {"soccer_team": "<uuid>"}` en los mercados de equipo (no en `TIE`). UUID estable por equipo (ACL-06).
- Totales: `strike_type: "greater"`, `floor_strike: 2.5`, `title: "Will over 2.5 goals be scored?"`, sufijo `-3` (ACL-09).

### 1.4 Horas (ACL-04)

| Campo | Valor (Tottenham–Arsenal, inicio real 16:30Z) | Uso |
| --- | --- | --- |
| `close_time` | 2026-12-08T16:30:00Z | inicio = `close_time − 48 h` (emparejado) |
| `occurrence_datetime` (1X2) | 2026-12-06T19:30:00Z | no usar (+3 h) |
| `occurrence_datetime` (totales) | 2026-12-06T20:30:00Z | no usar (+4 h) |
| fecha en el ticker | `26DEC06` | comprobación |

### 1.5 Reglas (ACL-08)
`rules_primary` (1X2): *"If Tottenham wins the Hull City vs Tottenham professional EPL soccer game originally scheduled for
Dec 14, 2026 after 90 minutes plus stoppage time (does not include extra time or penalties), then the market resolves to Yes."*
Totales y Champions usan la misma frase. Aplazamiento > 48 h o cancelación → se liquida a "fair price" (no a 0/1): en
fase 2, `result` puede no ser `yes`/`no`; la liquidación debe soportarlo (`void` con P/L real).
Orden local–visitante: en `title` y `rules_primary` va **local primero** ("Tottenham vs Arsenal" = Tottenham en casa).
Validar contra `home_team` de The Odds API en el spike.

### 1.6 Libro de órdenes (ACL-03)
`GET /markets/KXEPLGAME-26DEC14HULTOT-TOT/orderbook?depth=3`:

```json
{"orderbook_fp": {
  "no_dollars":  [["0.4000","800.00"],["0.4100","328.00"],["0.4200","1.00"]],
  "yes_dollars": [["0.5300","302.00"],["0.5400","456.00"],["0.5500","5.00"]]}}
```

Solo bids, ascendentes; mejor bid = último. Aquí: mejor bid Sí 55¢ (5 contratos) → ask No = 45¢ con 5 contratos;
mejor bid No 42¢ → ask Sí = 58¢. Sin `depth` devuelve todo el libro. Cantidades con decimales.

### 1.7 Límites
Cabeceras en `/orderbook`: `x-ratelimit-limit: 600`, `x-ratelimit-cost: 10`, `x-ratelimit-remaining`, `x-ratelimit-reset`
(segundos). `/markets` y `/events` no devolvieron esas cabeceras. Ver ACL-10. Un barrido de una liga = 2 llamadas
paginadas a `/markets?series_ticker=…&status=open&limit=200` (1X2 y totales).

### 1.8 Lo que el bot de tenis hace distinto (no copiar)
- `app/kalshi_client.py::_get_market_price` lee `yes_bid`/`yes_ask`/`last_price` como enteros: esos campos ya no vienen.
- El tenis firma todas las lecturas; aquí no hace falta.
- El tenis usa `expected_expiration_time` como hora: en fútbol es inicio + 3/4 h.

### 1.9 Códigos de equipo observados (30 nov 2026, solo equipos con mercado abierto)

| Liga | Serie | Código → `yes_sub_title` |
| --- | --- | --- |
| EPL | `KXEPLGAME` | `ARS` Arsenal, `AVL` Aston Villa, `BOU` Bournemouth, `BRE` Brentford, `BRI` Brighton, `CFC` Chelsea, `COV` Coventry, `CRY` Crystal Palace, `EVE` Everton, `FUL` Fulham, `HUL` Hull City, `IPS` Ipswich Town, `LEE` Leeds United, `LFC` Liverpool, `MCI` Manchester City, `MUN` Manchester United, `NEW` Newcastle, `NFO` Nottingham Forest, `SUN` Sunderland, `TOT` Tottenham |
| LaLiga | `KXLALIGAGAME` | `ALA` Alaves, `ATH` Bilbao, `ATM` Atletico, `BAR` Barcelona, `DEP` Deportivo De La Coruna, `ELC` Elche, `ESP` Espanyol, `GET` Getafe, `LEV` Levante, `MCF` Malaga, `OSA` Osasuna, `RBB` Real Betis, `RCC` Celta Vigo, `RMA` Real Madrid, `RSO` Real Sociedad, `RVC` Vallecano, `SAN` Santander, `SEV` Sevilla, `VCF` Valencia, `VIL` Villarreal |
| Serie A | `KXSERIEAGAME` | `ACM` Milan, `ATA` Atalanta, `BFC` Bologna, `CAG` Cagliari, `COM` Como, `FIO` Fiorentina, `FRO` Frosinone, `GEN` Genoa, `INT` Inter, `JUV` Juventus, `LAZ` Lazio, `LEC` Lecce, `MON` Monza, `NAP` Napoli, `PAR` Parma Calcio, `ROM` Roma, `SAS` Sassuolo, `TOR` Torino, `UDI` Udinese, `VEN` Venezia |
| Bundesliga | `KXBUNDESLIGAGAME` | `BMG` M´gladbach, `BMU` Bayern Munich, `BVB` Dortmund, `FCA` Augsburg, `HSV` Hamburg, `KOE` FC Köln, `LEV` Leverkusen, `M05` Mainz, `PAD` Paderborn, `RBL` Leipzig, `SCF` Freiburg, `SCH` Schalke, `SGE` Frankfurt, `SVE` Elversberg, `SVW` Bremen, `TSG` Hoffenheim, `UNI` Union Berlin, `VFB` Stuttgart |
| Ligue 1 | `KXLIGUE1GAME` | `ANG` Angers, `ASM` Monaco, `AUX` Auxerre, `EST` Troyes, `FCL` Lorient, `HAC` Le Havre, `LIL` Lille, `MAN` Le Mans, `NIC` Nice, `OL` Lyon, `OLM` Marseille, `PAR` Paris FC, `PSG` PSG, `RCL` Lens, `RCS` Strasbourg Alsace, `REN` Stade Rennais, `STB` Stade Brest 29, `TFC` Toulouse |
| Champions | `KXUCLGAME` | `AEK` AEK Athens, `ARS` Arsenal, `ASK` LASK, `ATM` Atletico, `AVL` Aston Villa, `BAR` Barcelona, `BMU` Bayern Munich, `BOG` Bodoe/Glimt, `BRU` Club Brugge, `BVB` Dortmund, `COM` Como, `FCP` Porto, `FEN` Fenerbahce, `FEY` Feyenoord, `GAL` Galatasaray, `INT` Inter, `LFC` Liverpool, `LIL` Lille, `MCI` Manchester City, `MUN` Manchester United, `NAP` Napoli, `PSG` PSG, `PSV` Eindhoven, `RBB` Real Betis, `RBL` Leipzig, `RCL` Lens, `RMA` Real Madrid, `ROM` Roma, `SBH` Sabah Masazir, `SHA` Shakhtar, `SLA` Slavia Prague, `SLO` Slovan Bratislava, `SPO` Sporting CP, `VFB` Stuttgart, `VIK` Viking, `VIL` Villarreal |

Esta lista es semilla para `team_alias` (lado Kalshi). Falta el lado The Odds API (necesita clave; spike).

---

## 2. The Odds API v4 (sin verificar aún: necesita `ODDS_API_KEY`)

Host `https://api.the-odds-api.com` (alcanzable desde el entorno; sin clave responde 401). Guía: https://the-odds-api.com/liveapi/guides/v4/

| Llamada | Coste | Uso |
| --- | --- | --- |
| `GET /v4/sports/{sport}/events?apiKey=…` | 0 créditos | Calendario (RF-01): `id`, `sport_key`, `commence_time` (UTC ISO), `home_team`, `away_team` |
| `GET /v4/sports/{sport}/odds?apiKey=…&regions=eu&markets=h2h,totals&bookmakers=pinnacle&oddsFormat=decimal` | 2 créditos por liga | Cuotas Pinnacle de toda la liga |
| `GET /v4/sports/{sport}/odds?…&markets=totals&eventIds=<id>` | 1 crédito | Cierre fase 2, solo el mercado apostado (confirmar en spike que `eventIds` no cambia el coste) |
| `GET /v4/sports?apiKey=…` | 0 | Comprobar claves de liga |

Respuesta `/odds` (forma esperada):
```json
[{"id": "e912…", "sport_key": "soccer_epl", "commence_time": "2026-12-06T16:30:00Z",
  "home_team": "Tottenham Hotspur", "away_team": "Arsenal",
  "bookmakers": [{"key": "pinnacle", "last_update": "2026-12-05T16:29:41Z",
    "markets": [
      {"key": "h2h", "last_update": "…", "outcomes": [
        {"name": "Tottenham Hotspur", "price": 3.90}, {"name": "Arsenal", "price": 1.98}, {"name": "Draw", "price": 3.70}]},
      {"key": "totals", "last_update": "…", "outcomes": [
        {"name": "Over", "price": 1.83, "point": 2.5}, {"name": "Under", "price": 2.07, "point": 2.5}]}]}]}]
```
- `h2h` incluye el empate como `"Draw"`. Mapear outcomes por nombre contra `home_team`/`away_team`, no por posición.
- `pinnacle_last_update` = `last_update` del **market** si existe; si no, el del bookmaker.
- Cabeceras: `x-requests-remaining`, `x-requests-used`, `x-requests-last`. Guardar `remaining` en cada toma (RNF-02).
- Si Pinnacle no aparece en un partido → sin precio justo, nunca otra casa (principio 3; flag `fuente_no_sharp` solo si
  Marcos introduce a mano otra fuente en el futuro).
- Claves esperadas: `soccer_epl`, `soccer_spain_la_liga`, `soccer_italy_serie_a`, `soccer_germany_bundesliga`,
  `soccer_france_ligue_one`, `soccer_uefa_champs_league`.

---

## 3. Telegram Bot API

- Crear bot con @BotFather → `TELEGRAM_BOT_TOKEN`. Obtener `TELEGRAM_CHAT_ID` escribiendo al bot y leyendo `getUpdates`.
- Librería recomendada: `python-telegram-bot` v21 (async, long polling; no necesita webhook ni puerto público).
- Filtro global: ignorar cualquier update cuyo `chat.id != TELEGRAM_CHAT_ID` (RNF-08), sin responder.
- Mensajes en texto plano o `MarkdownV2` con escape correcto (los `–`, `.`, `(`, `+` rompen MarkdownV2 si no se escapan).
  Recomendado: `parse_mode=HTML` con `html.escape`, más simple.
- Límite: ~30 mensajes/s global, 1 msg/s por chat recomendado: el notifier encola y espacia los envíos.

---

## 4. Variables de entorno

| Variable | Fase | Descripción |
| --- | --- | --- |
| `ODDS_API_KEY` | 1 | Clave de The Odds API (plan gratuito) |
| `TELEGRAM_BOT_TOKEN` | 1 | Token del bot |
| `TELEGRAM_CHAT_ID` | 1 | Único chat al que responde |
| `PARLAYPRO_DB_PATH` | 1 | Ruta SQLite (por defecto `parlaypro/data/parlaypro.db`; en Railway, el volumen) |
| `PARLAYPRO_CONFIG` | 1 | Ruta del `config.toml` (por defecto `parlaypro/config.toml`) |
| `KALSHI_BASE_URL` | 1 | Opcional, por defecto la de arriba |
| `KALSHI_API_KEY`, `KALSHI_API_SECRET` | 3 | Solo fase 3, con permiso mínimo. Ya existen en Railway para el bot de tenis |
| `DASHBOARD_TOKEN` | 2 | Token para el panel web de solo lectura |
