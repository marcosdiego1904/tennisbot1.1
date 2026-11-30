# CLAUDE.md

Este repositorio contiene dos proyectos independientes:

| Carpeta | Proyecto | Estado |
| --- | --- | --- |
| raíz (`main.py`, `app/`, `bot.py`, `static/`) | TennisBot: dashboard y bot de auto-venta de mercados de tenis en Kalshi. Ver `README.md` | En producción (Railway) |
| `parlaypro/` | ParlayPro: escáner de singles de fútbol Kalshi vs Pinnacle con alertas por Telegram | En construcción |

- Si la tarea es sobre ParlayPro, lee **`parlaypro/CLAUDE.md`** antes de nada y trabaja solo dentro de `parlaypro/`.
- No mezcles código entre proyectos: ParlayPro no importa de `app/`, y el bot de tenis no depende de `parlaypro/`.
- Nota para el bot de tenis: la API de Kalshi ya devuelve precios como `yes_bid_dollars` (texto en dólares) en lugar de
  `yes_bid` entero; ver `parlaypro/docs/APIS.md §1.8` antes de tocar `app/kalshi_client.py`.
