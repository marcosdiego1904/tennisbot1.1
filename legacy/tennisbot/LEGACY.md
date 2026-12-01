# Archivado — TennisBot

Este es el antiguo bot de tenis (dashboard FastAPI + auto-venta). Se archivó el 1 dic 2026 al convertir el repo en
ParlayPro. **No se despliega** (Railway arranca `python -m parlaypro` desde la raíz) y ParlayPro no importa nada de aquí.

Aviso: Kalshi ya no devuelve `yes_bid` / `yes_ask` / `last_price` como enteros, sino `*_dollars` en texto
(`"0.5500"`); `app/kalshi_client.py` y `bot.py` siguen leyendo los campos antiguos. Si algún día se reactiva, hay que
adaptarlos (ver `docs/APIS.md §1`). Para ejecutarlo: `cd legacy/tennisbot && pip install -r requirements.txt && python main.py`.
