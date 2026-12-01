# ParlayPro — escáner de singles de fútbol en Kalshi

Compara cada mercado de fútbol de Kalshi (Premier, LaLiga, Serie A, Bundesliga, Ligue 1 y Champions; picks
"X no gana" y Under 2.5/3.5/4.5) con el precio justo de Pinnacle sin margen y avisa por Telegram **solo** cuando una
apuesta suelta tiene edge neto ≥ +2 puntos. Marcos decide y apuesta a mano (fase 1); el bot calcula, alerta y registra.
Nunca coloca órdenes.

> El antiguo bot de tenis está archivado en [`legacy/tennisbot/`](legacy/tennisbot/LEGACY.md).

## Puesta en marcha (Railway, mismo servicio que el bot de tenis)

1. Fusiona la rama en `main`: Railway redepliega y arranca `python -m parlaypro` (ver `railway.toml`).
2. En *Variables* del servicio añade (las de Kalshi ya existen):
   - `ODDS_API_KEY` — clave gratuita de https://the-odds-api.com
   - `TELEGRAM_BOT_TOKEN` — crea el bot con @BotFather
   - `TELEGRAM_CHAT_ID` — escribe al bot y mira `https://api.telegram.org/bot<TOKEN>/getUpdates` → `message.chat.id`
3. El volumen existente (`/app/data`) guarda `data/parlaypro.db`. Si el servicio no tiene volumen, créalo montado en
   `/app/data`; sin volumen se pierde el registro en cada deploy.
4. Al arrancar recibirás "🤖 ParlayPro arrancado". El bankroll inicial es $500 (`config.toml`); cámbialo con `/bankroll`.

Variables opcionales y detalles: [`.env.example`](.env.example), [`docs/APIS.md §4`](docs/APIS.md).

## Qué hace y cuándo

| Momento | Qué pasa | Créditos Odds API |
| --- | --- | --- |
| Cada hora | Calendario (The Odds API `/events`) + mercados Kalshi + emparejado | 0 |
| Lunes y jueves 10:00 ET | Barrido: cuotas Pinnacle de cada liga con partidos en 7 días | 2 por liga |
| T−18 h del primer partido del día | Toma "día antes" de la liga | 2 por liga-día |
| T−77 min | Recordatorio de alineaciones (partidos con piernas en vigilancia) | 0 |
| T−75 y T−62 min | Tomas Pinnacle de la ventana de alineaciones + libro Kalshi cada 90 s | 2 por toma |
| T−10 min | Corte: ya no hay alertas; lo pendiente caduca | 0 |
| 21:00 ET | Resumen diario | 0 |

Con < 40 créditos solo se hacen tomas de alineaciones; a 0 no se llama.

## Comandos de Telegram

| Comando | Qué hace |
| --- | --- |
| `/apostado <id> <contratos> <precio> [limite\|mercado]` | Registra lo que ejecutaste en Kalshi |
| `/ajuste <id> <±puntos> <motivo>` | Ajuste manual por una noticia (máx. ±5; más → descartada) |
| `/sinconfirmar <id>` | Datos importantes sin confirmar → stake × 0.5 |
| `/descartar <id> <motivo>` | Descarta la pierna |
| `/alias <nombre_kalshi> = <nombre The Odds API>` | Corrige un emparejado dudoso |
| `/bankroll <usd>` | Fija el balance (si había pausa, la levanta) |
| `/hoy` · `/creditos` · `/ayuda` | Estado del día, créditos, ayuda |

## Desarrollo

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q                                  # 108 tests, sin red
python -m parlaypro --dry-run --once       # un tick real; alertas a stdout
python -m parlaypro --dry-run --no-odds    # en bucle, sin gastar créditos
python scripts/export_csv.py registro.csv  # export del registro (RF-17)
```

Documentación: [`CLAUDE.md`](CLAUDE.md) (reglas para Claude Code), [`docs/SPEC.md`](docs/SPEC.md) (fuente de verdad),
[`docs/ACLARACIONES.md`](docs/ACLARACIONES.md), [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md),
[`docs/TESTS.md`](docs/TESTS.md), [`docs/PLAN.md`](docs/PLAN.md), [`SPIKE.md`](SPIKE.md).
