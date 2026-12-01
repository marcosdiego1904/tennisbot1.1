# CLAUDE.md — ParlayPro (escáner de singles de fútbol en Kalshi)

Este repo **es** ParlayPro: compara mercados de fútbol de Kalshi con el precio justo de Pinnacle sin margen y avisa por
Telegram cuando una apuesta suelta tiene edge neto ≥ +2. El antiguo bot de tenis está archivado en `legacy/tennisbot/`
(no se despliega, no se importa, no se toca salvo que Marcos lo pida).

## Orden de lectura obligatorio

1. `docs/SPEC.md` — especificación original de Marcos. **Fuente de verdad** de reglas, fórmulas y umbrales.
2. `docs/ACLARACIONES.md` — decisiones que resuelven huecos y contradicciones de la spec. Prevalecen sobre la spec
   *solo* en los puntos que tratan explícitamente.
3. `docs/APIS.md` — lo verificado en vivo de Kalshi (30 nov 2026), The Odds API y Telegram. Formatos reales de campos.
4. `docs/ARQUITECTURA.md` — estructura, módulos, esquema SQLite, configuración, planificador.
5. `docs/TESTS.md` — casos dorados recalculados. Son los tests de aceptación.
6. `docs/PLAN.md` — hitos en orden con criterio de terminado (casillas `[x]` = hecho). Fase 1 implementada.
7. `SPIKE.md` — respuestas del spike (parcial; la parte de The Odds API y Telegram queda para después).

Precedencia: `ACLARACIONES.md` (en lo que trata) > `SPEC.md` > `ARQUITECTURA.md` > `PLAN.md` > tu criterio.
Contradicción nueva → añádela a `docs/ACLARACIONES.md` como `PENDIENTE MARCOS`, elige la opción más conservadora
(la que genera menos alertas APOSTAR) y sigue.

## Reglas no negociables

- **Nunca colocar órdenes reales en Kalshi** en las fases 1 y 2. Las credenciales de Kalshi (`KALSHI_API_KEY`,
  `KALSHI_API_SECRET`) solo se usan para firmar **lecturas**. No hay endpoint de escritura en el código hasta la fase 3
  (RF-23, con "Sí" explícito por orden).
- **No inventar probabilidades** ni rellenar datos que faltan (principios 1–3, RNF-05).
- **Precios Kalshi en centavos enteros** en todo el dominio; probabilidades `float` 0–1; edges en puntos; horas UTC.
  La API devuelve dólares como texto (`"0.5500"`): se convierte en `kalshi_client`, nunca dentro de `pricing`/`edge`/`risk`.
- **Funciones de cálculo puras** (`pricing`, `edge`, `risk`, `state`, `plan_jobs`, `format_alert`, parser de comandos):
  sin red, sin BD, sin reloj.
- **Umbrales en `config.toml`** (RNF-11). Valores por defecto = los de la spec + ACLARACIONES.
- **Secretos solo en variables de entorno** (RNF-08). Nunca en el repo, logs ni mensajes.
- **Tomas inmutables** (`odds_snapshot`, `kalshi_quote`): solo insertar. Todo cálculo guarda los ids de origen (RNF-06).
- **Créditos de The Odds API**: ninguna llamada a `/odds` fuera del `scheduler`. Los tests nunca llaman a APIs reales.

## Convenciones

- Python ≥ 3.11 (Railway usa `.python-version` = 3.12). Paquete en `parlaypro/`, tests en `tests/`.
- Código en inglés; **valores de dominio exactamente como en la spec** (`descartado`, `vigilancia`, `apostar`,
  `alertado`, `apostado`, `caducado`; flags `sin_confirmar`, `stale`, `libro_caro`…; picks `no_home`, `u35`…).
- Cita ids en docstrings, tests y commits: `RF-08`, `RNF-04`, `7.7.3`, `ACL-07`.
- Textos para Marcos en español; horas mostradas en ET.

## Comandos

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q                          # todos los tests, sin red
python -m parlaypro --dry-run --once   # un tick real; alertas a stdout en vez de Telegram
python -m parlaypro --no-odds          # no llama a /odds (no gasta créditos)
python -m parlaypro                    # producción (Railway)
python scripts/export_csv.py out.csv
```

## Despliegue

Mismo servicio de Railway que usaba el bot de tenis (`railway.toml` en la raíz). Mismo volumen: la BD va en
`data/parlaypro.db` (la antigua `data/orders.db` del tenis no se toca). Variables: ver `docs/APIS.md §4`.
