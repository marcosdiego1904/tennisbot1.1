# CLAUDE.md — ParlayPro (escáner de singles de fútbol en Kalshi)

Este directorio es un proyecto **independiente** del bot de tenis que vive en la raíz del repo.
Aquí se construye el escáner descrito en `docs/SPEC.md`. Lee este archivo entero antes de tocar nada.

## Orden de lectura obligatorio

1. `docs/SPEC.md` — especificación original de Marcos. **Fuente de verdad** de reglas, fórmulas y umbrales.
2. `docs/ACLARACIONES.md` — decisiones que resuelven huecos y contradicciones de la spec. Prevalecen sobre la spec
   *solo* en los puntos que tratan explícitamente. Si una decisión está marcada `PENDIENTE MARCOS`, usa el valor por
   defecto indicado y déjalo en configuración.
3. `docs/APIS.md` — lo que se verificó en vivo de Kalshi (30 nov 2026), The Odds API y Telegram. Formatos reales de campos.
4. `docs/ARQUITECTURA.md` — estructura de carpetas, módulos, esquema SQLite, configuración, planificador.
5. `docs/TESTS.md` — casos dorados con valores recalculados. Son los tests de aceptación.
6. `docs/PLAN.md` — hitos en orden, con criterio de terminado. Trabaja **un hito por vez**.
7. `SPIKE.md` — respuestas del spike (parcialmente rellenado). Complétalo antes de la fase 1.

Precedencia si algo choca: `ACLARACIONES.md` (en lo que trata) > `SPEC.md` > `ARQUITECTURA.md` > `PLAN.md` > tu criterio.
Si encuentras una contradicción nueva, **no la resuelvas en silencio**: añádela a `docs/ACLARACIONES.md` como
`PENDIENTE MARCOS`, elige la opción más conservadora (la que genera menos alertas APOSTAR) y sigue.

## Reglas no negociables

- **Nunca colocar órdenes reales en Kalshi** en las fases 1 y 2. No existe código de escritura en Kalshi hasta la fase 3,
  y en la fase 3 solo tras un "Sí" explícito por orden en Telegram (RF-23). No reutilices `app/kalshi_orders.py`.
- **No inventar probabilidades** ni rellenar datos que faltan (principios 1–3 de la spec, RNF-05). Si falta un dato
  crítico, la pierna no existe: se marca y se avisa.
- **Precios Kalshi en centavos enteros** (`int`) en todo el dominio. Probabilidades en `float` 0–1. Edges en puntos
  porcentuales (`float`). Horas en UTC (`datetime` con tz). La API de Kalshi devuelve dólares como texto
  (`"0.5500"`): conviértelos a centavos en el borde (cliente), nunca dentro de `pricing`/`edge`/`risk`.
- **Funciones de cálculo puras** (`pricing`, `edge`, `risk`): sin red, sin base de datos, sin reloj. Reciben todo por
  parámetro (incluido `now` y el modelo de comisiones). Así se testean con los números de `docs/TESTS.md`.
- **Umbrales en configuración** (`config.toml`), nunca literales en el código (RNF-11). Valores por defecto = los de la spec.
- **Secretos solo en variables de entorno** (RNF-08). Nunca en el repo, nunca en logs, nunca en mensajes de Telegram.
- **Tomas inmutables**: `odds_snapshot` y `kalshi_quote` solo se insertan. Todo cálculo guarda los ids de las tomas de
  las que salió (RNF-06).
- **Presupuesto de créditos**: ninguna llamada a `/odds` de The Odds API fuera del `scheduler`. Los tests nunca llaman a
  APIs reales (usa fixtures JSON en `tests/fixtures/`). Hay un único script manual del spike que sí llama, y gasta créditos.
- **No tocar el bot de tenis**: nada de editar `app/`, `bot.py`, `main.py`, `static/`, `requirements.txt` de la raíz ni
  `data/orders.db`. ParlayPro no importa nada de `app/` (tiene efectos al importar). Si necesitas algo de allí
  (p. ej. la firma RSA-PSS para la fase 3), cópialo y adáptalo dentro de `parlaypro/`.

## Convenciones

- Python 3.12. Paquete en `parlaypro/src/parlaypro/`, tests en `parlaypro/tests/`. Dependencias en `parlaypro/pyproject.toml`.
- Identificadores de código en inglés; **los valores de dominio se escriben exactamente como en la spec** (estados
  `descartado`, `vigilancia`, `apostar`, `alertado`, `apostado`, `caducado`; flags `sin_confirmar`, `stale`, `libro_caro`…;
  picks `no_home`, `u35`…). Así el código se puede comparar con la spec palabra por palabra.
- Cita el id del requisito en docstrings, tests y commits: `RF-08`, `RNF-04`, `7.7.3`, `ACL-07`.
  Ejemplo de commit: `feat(edge): ruta B empate+rival y elección de la más barata (RF-08, 7.5)`.
- Tests con `pytest`. Comparaciones de floats con `pytest.approx(abs=...)` usando las tolerancias de `docs/TESTS.md`.
- Textos para Marcos (alertas, comandos, logs de negocio) en español. Horas mostradas en ET (`America/New_York`).

## Cómo trabajar

1. Lee `docs/PLAN.md` y localiza el primer hito no terminado (las casillas `[x]` indican lo hecho).
2. Antes de programar un módulo de cálculo, escribe sus tests con los casos de `docs/TESTS.md`.
3. Al terminar un hito: `pytest` en verde, marca las casillas en `docs/PLAN.md`, actualiza `SPIKE.md` o
   `docs/ACLARACIONES.md` si aprendiste algo, y haz commit.
4. Si un hito necesita una decisión de Marcos que no está en `ACLARACIONES.md`, pregúntale antes de seguir con ese
   punto (puedes avanzar en otro hito independiente).

## Comandos

```bash
cd parlaypro
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest -q                                   # todos los tests (sin red)
python -m parlaypro --dry-run               # proceso completo, Telegram a stdout, sin gastar créditos (usa fixtures)
python -m parlaypro                         # producción
python scripts/spike_kalshi.py              # spike: lectura pública de Kalshi, no gasta nada
python scripts/spike_oddsapi.py --confirm   # spike: GASTA créditos de The Odds API (~12)
```
