# Prompts para Claude Code

Pega uno por sesión (o uno tras otro en la misma). Cada prompt asume que Claude lee `parlaypro/CLAUDE.md` primero.
Trabaja en una rama nueva por hito si quieres revisar cada uno por separado.

---

### 0. Arranque (primera sesión)
```
Vamos a construir ParlayPro dentro de parlaypro/. Lee parlaypro/CLAUDE.md y todos los documentos que indica, en ese
orden. No escribas código todavía: resúmeme en 10 líneas qué vas a construir, confirma que entiendes la precedencia
SPEC/ACLARACIONES y dime si ves alguna contradicción nueva que no esté en ACLARACIONES.md.
```

### 1. Andamiaje y cálculo puro (M0–M3, no necesita claves)
```
Haz los hitos M0, M1, M2 y M3 de parlaypro/docs/PLAN.md, en orden, escribiendo primero los tests con los valores de
parlaypro/docs/TESTS.md (T1–T7 en su parte pura). Sin red y sin tocar nada fuera de parlaypro/ salvo el .gitignore.
Al terminar cada hito: pytest en verde, marca las casillas en PLAN.md y haz commit citando los ids (RF-xx, ACL-xx).
```

### 2. Spike (M4) — antes, ten listas las claves
Variables necesarias en la sesión: `ODDS_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.
```
Haz el hito M4 (spike) de parlaypro/docs/PLAN.md. Escribe scripts/spike_kalshi.py y scripts/spike_oddsapi.py; ejecuta
el de Kalshi; antes de ejecutar el de The Odds API dime cuántos créditos va a gastar y espera mi OK. Guarda las
respuestas como fixtures, construye data/aliases.csv para la jornada completa, rellena SPIKE.md y actualiza
ACLARACIONES.md si algo no coincide. La orden real de 1 contrato la hago yo a mano: pregúntame el resultado.
```

### 3. Clientes y emparejado (M5–M6)
```
Haz los hitos M5 y M6 de parlaypro/docs/PLAN.md usando solo las fixtures del spike en los tests (respx, sin red).
Comprueba que la jornada real del spike se empareja al 100 %.
```

### 4. Evaluador, alertas y comandos (M7–M8)
```
Haz los hitos M7 y M8 de parlaypro/docs/PLAN.md. El texto de la alerta APOSTAR de 9.1 debe coincidir con el ejemplo de
la sección 8.4 de la spec (test de snapshot). Telegram en modo --dry-run para los tests.
```

### 5. Planificador, registro e integración (M9–M11)
```
Haz los hitos M9, M10 y M11 de parlaypro/docs/PLAN.md, incluidas las simulaciones de punta a punta T10. Luego deja el
proceso listo para Railway como segundo servicio (ARQUITECTURA.md §11) y escribe parlaypro/README.md con cómo
arrancarlo, variables de entorno y comandos de Telegram. No lo despliegues: dime qué tengo que configurar yo.
```

### 6. Revisión antes de poner dinero
```
Revisa parlaypro/ contra parlaypro/docs/SPEC.md y ACLARACIONES.md requisito por requisito (RF-01..RF-17,
RNF-01..RNF-12). Devuélveme una tabla: requisito, dónde está implementado, test que lo cubre, estado. Señala cualquier
umbral escrito en el código en lugar de en config.toml y cualquier camino que pueda generar una alerta APOSTAR con
emparejado fuzzy, cuota stale, menos de 10 min o edge < +2.
```

### Fase 2 y 3
```
La fase 1 pasó su puerta (2 semanas sin errores). Haz los hitos M12–M16 de parlaypro/docs/PLAN.md.
```
```
El CLV medio de las primeras 100 apuestas es > 0. Haz el hito M17 (executor) con confirmación explícita por orden.
Nada de órdenes sin mi "Sí" en Telegram.
```
