# ParlayPro — escáner de singles de fútbol en Kalshi

Compara cada mercado de fútbol de Kalshi (6 ligas, "X no gana" y unders 2.5/3.5/4.5) con el precio justo de Pinnacle
sin margen y avisa por Telegram solo cuando una apuesta suelta tiene edge neto ≥ +2 puntos. Marcos apuesta a mano.

**Estado:** especificado, sin código. Proyecto independiente del bot de tenis de la raíz del repo.

| Documento | Para qué |
| --- | --- |
| [`CLAUDE.md`](CLAUDE.md) | Instrucciones para Claude Code (reglas, convenciones, orden de lectura) |
| [`docs/SPEC.md`](docs/SPEC.md) | Especificación original — fuente de verdad |
| [`docs/ACLARACIONES.md`](docs/ACLARACIONES.md) | Decisiones sobre huecos y contradicciones + preguntas abiertas |
| [`docs/APIS.md`](docs/APIS.md) | Kalshi verificado en vivo, The Odds API, Telegram, variables de entorno |
| [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md) | Carpetas, módulos, esquema SQLite, config, planificador, despliegue |
| [`docs/TESTS.md`](docs/TESTS.md) | Casos dorados recalculados (tests de aceptación) |
| [`docs/PLAN.md`](docs/PLAN.md) | Hitos M0–M17 con criterio de terminado |
| [`docs/PROMPTS.md`](docs/PROMPTS.md) | Prompts listos para pegar en Claude Code |
| [`SPIKE.md`](SPIKE.md) | Respuestas del spike (parcial) |

Para empezar: abre Claude Code en este repo y pega el prompt 0 de `docs/PROMPTS.md`.
