# Demo: automatización de leads y reportes para pymes

> **DATOS FICTICIOS.** Clínica Dental Sonrisa Ejemplo y Burger Bahía Ejemplo no existen. Los leads, correos, teléfonos y cifras son material de demostración.

## Qué problema resuelve

«Se nos pierden las cotizaciones en el correo.» Cada consulta (formulario web o correo) entra por un pipeline único: se **normaliza → clasifica y resume → guarda → exporta**, y cada mañana llega un reporte con los urgentes. No es un CRM: es el tramo automático entre «entró un mensaje» y «alguien lo ve ordenado».

## Requisitos

Python 3.12+ (el Dockerfile usa 3.13-slim) o Docker. No necesita API keys para funcionar.

## Arranque

Primera vez:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m app.seed    # carga leads de ejemplo (o usa SEED_ON_EMPTY=1)
DEMO_ABIERTA=1 uvicorn app.main:app --reload --port 8000
```

Después (un comando):

```bash
DEMO_ABIERTA=1 uvicorn app.main:app --reload --port 8000
```

Docker (app + Postgres 16, con seeds):

```bash
docker compose up --build
```

Abre http://127.0.0.1:8000 (dashboard), `/form` y `/simulate-email`.

## Cómo probarlo

- **Formulario:** `/form` (clínica) o `/form?biz=hamburgueseria`. El lead aparece en el dashboard.
- **Pegar un correo:** `/simulate-email` → «Cargar ejemplo: burger_evento» → enviar. Queda `pedido_evento`, urgencia alta, con `next_action`.
- **Webhook real:** `POST /api/inbound-email` con JSON `{from, subject, text, business?}` o estilo Mailgun `{sender, subject, body-plain}`. Con `INBOUND_WEBHOOK_SECRET` exige el header `X-Webhook-Secret`.

## Clasificador: reglas vs LLM

Sin `OPENAI_API_KEY` se usan reglas deterministas (palabras clave, número de personas, urgencia por «hoy», «dolor», día de la semana, reclamos). Con clave, LangChain pide una salida estructurada (`gpt-4o-mini` por defecto) restringida a la taxonomía; si falla o devuelve una categoría inválida, se vuelve a reglas. Cada lead guarda `classifier = rules|llm`. El resumen de urgencias dentales no da indicación clínica.

Taxonomía: clínica `agenda, informacion, precios, reclamo, otro`; hamburguesería `pedido_evento, pedido_normal, proveedor, reclamo, trabajo, otro`.

## Exportación: CSV vs Google Sheets

Cada lead nuevo reescribe `data/exports/leads.csv` (snapshot completo, idempotente); también con `POST /api/export` o el botón del dashboard. Los textos que empiezan con `=`, `+`, `-` o `@` se escriben con un apóstrofo delante para que Excel no los ejecute como fórmula (vienen del formulario público). Si defines `GOOGLE_SERVICE_ACCOUNT_JSON` (ruta a un JSON **local**, nunca en el repo) y `GOOGLE_SHEET_ID`, se escribe además la pestaña `Leads` en modo RAW (Sheets guarda el texto tal cual, sin evaluar fórmulas). Comparte la hoja con el correo de la cuenta de servicio.

## Reporte diario

`POST /api/jobs/daily-report` (o el botón «Generar reporte de ahora») arma el digest de las **últimas 24 horas**: totales, urgentes con `next_action`, conteo por categoría y el resto de leads. Los leads descartados no cuentan como urgentes. Si la misma persona (mismo correo, sin distinguir mayúsculas) escribe otra vez al mismo negocio por la misma categoría dentro de 24 h, el lead nuevo queda marcado «posible duplicado de L-…» (en el panel y en el detalle) y el reporte lo lista aparte en vez de contarlo dos veces; nada se borra. Se guarda en `data/exports/reportes/YYYY-MM-DD.md` y en `report_runs` (la API devuelve solo `reportes/YYYY-MM-DD.md`, no la ruta del servidor). Se envía por SMTP (STARTTLS) y/o Telegram solo si hay credenciales; si no, queda el archivo y el proceso no falla. Un job de APScheduler lo dispara a `DAILY_REPORT_HOUR:MINUTE` en `TIMEZONE` (default 09:00 America/Santiago).

**Trampa del free tier:** si el servicio se duerme (p. ej. Render free), el scheduler in-process no corre. Opciones: usar el botón manual, un cron externo (cron-job.org) que haga `POST /api/jobs/daily-report` con el header `X-Cron-Secret` (variable `CRON_SECRET`), o un plan que no duerma.

## Endpoints

| Método | Ruta | Uso |
| --- | --- | --- |
| GET | `/` | Dashboard (filtros `source, business, urgency, status, q`, paginado de 20) |
| GET | `/leads/{id}` · POST `/leads/{id}/status` | Detalle y cambio de estado |
| GET | `/form` · `/simulate-email` | Formulario público y simulador de correo |
| POST | `/api/leads` | JSON o form-urlencoded → 201 |
| POST | `/api/inbound-email` | Webhook de correo → 201 |
| POST | `/api/export` | CSV/Sheets → 202 |
| POST | `/api/jobs/daily-report` | Genera el reporte ahora |
| GET | `/api/stats` · `/health` | Métricas y estado |

## Tests

```bash
pytest -q
```

SQLite temporal, sin red, sin API keys, sin Google ni SMTP (todo mockeado).

## Limitaciones

- No es un CRM. No lee un buzón IMAP real: el correo entra por webhook (IMAP sería una ampliación).
- Duplicados: la marca es una ayuda, no una regla (una persona puede pedir dos eventos distintos). La tarjeta «Urgentes nuevos» del panel todavía cuenta también los marcados como posible duplicado; el reporte no.
- Seguridad: **el panel falla cerrado.** Sin `DASHBOARD_PASSWORD`, el dashboard, el detalle, `/api/export`, `/api/stats`, el simulador y el reporte manual responden 503 «Panel cerrado», salvo que se active a propósito `DEMO_ABIERTA=1` (solo para demos locales con datos ficticios; así lo hacen los comandos de arranque de arriba y `docker-compose.yml`). Con datos reales: defina `DASHBOARD_PASSWORD` y no use `DEMO_ABIERTA`. Con `DASHBOARD_PASSWORD`, esas rutas piden login (cookie de sesión aleatoria de 8 h, `Secure` bajo HTTPS; 5 intentos fallidos bloquean la IP 5 min). El formulario público y el webhook de correo siguen abiertos pero limitados a 60 req/min por IP (`RATE_LIMIT_PER_MINUTE`, en memoria por proceso).
- Un solo proceso: el scheduler in-process no es multi-instancia.
- El simulador de correo (`/api/simulate-email`) se desactiva (403) si defines `INBOUND_WEBHOOK_SECRET` sin `DASHBOARD_PASSWORD`; con contraseña, solo funciona con sesión iniciada.
- `POST /api/jobs/daily-report` sin `CRON_SECRET` ni `DASHBOARD_PASSWORD` solo responde con `DEMO_ABIERTA=1`; en ese modo cualquiera con acceso a la URL podría disparar correo/Telegram.

## Costos

Mostrar la demo: USD 0–5/mes. LLM opcional: USD 1–8/mes. Mailtrap gratis para pruebas SMTP; Telegram Bot API y Google Sheets son gratis en cuotas normales. Hosting, LLM y planilla del cliente van por su cuenta.

## Guion de 2 minutos

1. **0:00–0:20** Abre el dashboard. Señala métricas y el aviso de datos ficticios. «Esto es lo que vería el dueño a la mañana, en vez de 15 correos sueltos.»
2. **0:20–0:50** En `/form`, envía una consulta de limpieza a tu nombre. Vuelve al dashboard: categoría, resumen y urgencia.
3. **0:50–1:25** En `/simulate-email` carga el evento de 40 personas y envíalo. En el detalle, lee el `next_action` («cotizar catering, responder hoy»).
4. **1:25–1:45** «Generar reporte de ahora»: totales del día y el urgente del evento.
5. **1:45–2:00** «La planilla puede ir a Google Sheets con una cuenta de servicio; el correo o Telegram de las 9:00 es opcional. Las API las paga el cliente.»

## Precio de referencia

USD 250–700 según alcance (CLP 950 = USD 1, referencial); mantención opcional USD 50–150/mes. IMAP, ERP o POS se cotizan aparte.

## Estructura

`app/` (main, ingest, classify, report, scheduler, exports, notify_*) · `data/seeds/` · `templates/` · `static/` · `tests/`.

## Cliente nuevo (solo cambia el contenido)

Cada negocio es un archivo JSON en `data/businesses/` (reglas de clasificación, categorías, textos del formulario).

1. Copia `data/businesses/_template.json` a `data/businesses/minegocio.json` (el nombre del archivo es el id).
2. Edita nombre, categorías y reglas (`all` son expresiones regulares sobre el texto sin tildes). Un perfil inválido falla al arrancar con un error claro.
3. El formulario queda en `/form?biz=minegocio`, aparece en el menú y en los filtros del dashboard. Con `OPENAI_API_KEY`, el clasificador LLM usa las mismas categorías.

Para guardar los perfiles de un cliente fuera del repo: `BUSINESSES_DIR=/ruta`. `tests/test_new_client.py` cubre el flujo.
