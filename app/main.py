from __future__ import annotations

import hmac
import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import config, db, export_sheets, ingest, notify_email, notify_telegram, profiles, scheduler, seed
from .models import Lead
from .report import run_daily_report
from .schemas import LeadDraft, LeadIn, StatusIn
from .security import LoginLimiter, RateLimiter, SessionStore, client_ip, is_https

log = logging.getLogger("app")
MAX_BODY = 100_000
PAGE = 20
CATEGORIES = ["agenda", "informacion", "precios", "reclamo", "pedido_evento", "pedido_normal", "proveedor", "trabajo", "otro"]


class NeedLogin(Exception):
    pass


class PanelSinClave(Exception):
    """No hay DASHBOARD_PASSWORD ni DEMO_ABIERTA=1: el panel no se sirve."""


MENSAJE_SIN_CLAVE = ("Panel cerrado: defina DASHBOARD_PASSWORD. Solo para una demo local con datos "
                     "ficticios puede usar DEMO_ABIERTA=1.")


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.reset_engine()
        db.init_db()
        if config.flag("SEED_ON_EMPTY"):
            with db.session_scope() as s:
                seed.seed_if_empty(s)
        app.state.scheduler = scheduler.start()
        yield
        if app.state.scheduler:
            app.state.scheduler.shutdown(wait=False)

    app = FastAPI(title="Central de leads (datos ficticios)", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=config.BASE_DIR / "static"), name="static")
    templates = Jinja2Templates(directory=config.BASE_DIR / "templates")
    tz = ZoneInfo(config.timezone())
    templates.env.filters["cl"] = lambda d: d.replace(tzinfo=timezone.utc).astimezone(tz).strftime("%d-%m-%Y %H:%M") if d else ""
    def datos_legibles(extra: dict | None) -> str:
        partes = []
        for k, v in (extra or {}).items():
            if k == "posible_duplicado_de":
                continue
            partes.append(f"{v} personas" if k == "personas" else f"{k.replace('_', ' ')}: {v}")
        return " · ".join(partes)

    templates.env.filters["legible"] = datos_legibles
    templates.env.globals.update(banner=config.FICTION_BANNER, businesses=profiles.names(), profiles=profiles.load_all(), statuses=config.STATUSES)

    def to_dict(l: Lead) -> dict:
        return {"public_id": l.public_id, "source": l.source, "business": l.business, "name": l.name,
                "email": l.email, "category": l.category, "urgency": l.urgency, "sentiment": l.sentiment,
                "status": l.status, "summary": l.summary, "next_action": l.next_action,
                "classifier": l.classifier, "created_at": l.created_at.isoformat()}

    def stats(s: Session) -> dict:
        now_cl = datetime.now(tz)
        today = now_cl.replace(hour=0, minute=0, second=0, microsecond=0)
        week = today - timedelta(days=today.weekday())
        utc = lambda d: d.astimezone(timezone.utc).replace(tzinfo=None)  # noqa: E731
        cnt = lambda *w: s.scalar(select(func.count(Lead.id)).where(*w)) or 0  # noqa: E731
        # Igual que el reporte: un posible duplicado no es un urgente nuevo más. Se filtra en Python
        # (pocos registros) para no depender de funciones JSON distintas en SQLite y PostgreSQL.
        urgentes = s.scalars(select(Lead.extra).where(Lead.urgency == "alta", Lead.status == "nuevo")).all()
        urgent_new = sum(1 for e in urgentes if not (e or {}).get("posible_duplicado_de"))
        return {
            "total": cnt(), "today": cnt(Lead.created_at >= utc(today)), "week": cnt(Lead.created_at >= utc(week)),
            "urgent_new": urgent_new,
            "by_source": dict(s.execute(select(Lead.source, func.count()).group_by(Lead.source)).all()),
            "by_category": dict(s.execute(select(Lead.category, func.count()).group_by(Lead.category)).all()),
        }

    async def read_payload(request: Request) -> dict:
        try:
            declared = int(request.headers.get("content-length") or 0)
        except ValueError:
            raise HTTPException(400, "Content-Length inválido")
        if declared > MAX_BODY:
            raise HTTPException(413, "Cuerpo demasiado grande")
        raw = await request.body()
        if len(raw) > MAX_BODY:
            raise HTTPException(413, "Cuerpo demasiado grande")
        ctype = request.headers.get("content-type", "")
        try:
            if "application/json" in ctype:
                data = json.loads(raw or b"{}")
            else:
                from urllib.parse import parse_qsl
                data = dict(parse_qsl(raw.decode("utf-8", "replace")))
        except ValueError:
            raise HTTPException(400, "Cuerpo inválido")
        if not isinstance(data, dict):
            raise HTTPException(400, "Cuerpo inválido")
        return data

    # ---- acceso --------------------------------------------------------
    login_limiter, sessions = LoginLimiter(), SessionStore()
    api_limiter = RateLimiter(config.int_env("RATE_LIMIT_PER_MINUTE", 60))
    COOKIE = "dash_auth"

    @app.exception_handler(NeedLogin)
    async def _need_login(request: Request, exc: NeedLogin):
        if request.method != "GET" or request.url.path.startswith("/api"):
            return JSONResponse({"detail": "Se requiere iniciar sesión (DASHBOARD_PASSWORD)"}, status_code=401)
        return RedirectResponse("/login", status_code=303)

    @app.exception_handler(PanelSinClave)
    async def _panel_sin_clave(request: Request, exc: PanelSinClave):
        if request.method != "GET" or request.url.path.startswith("/api"):
            return JSONResponse({"detail": MENSAJE_SIN_CLAVE}, status_code=503)
        return HTMLResponse(f"<!doctype html><html lang=\"es\"><title>Panel cerrado</title><h1>Panel cerrado</h1>"
                            f"<p>{MENSAJE_SIN_CLAVE}</p></html>", status_code=503)

    def throttle(request: Request) -> None:
        if not api_limiter.hit(client_ip(request)):
            raise HTTPException(429, "Demasiadas solicitudes; intenta en un minuto")

    def require_dash(request: Request) -> None:
        """Sin DASHBOARD_PASSWORD el panel solo se abre con DEMO_ABIERTA=1 (demo con datos ficticios)."""
        pw = config.env("DASHBOARD_PASSWORD")
        if not pw:
            if config.demo_abierta():
                return
            raise PanelSinClave()
        ip = client_ip(request)
        if login_limiter.blocked(ip):
            raise HTTPException(429, "Demasiados intentos; espera unos minutos")
        if sessions.valid(request.cookies.get(COOKIE)):
            return
        sup = request.headers.get("x-dashboard-password", "")
        if sup and hmac.compare_digest(sup, pw):
            return
        if sup:
            login_limiter.fail(ip)
        raise NeedLogin()

    def require_simulate(request: Request) -> None:
        if config.env("DASHBOARD_PASSWORD"):
            return require_dash(request)
        if config.env("INBOUND_WEBHOOK_SECRET"):
            raise HTTPException(403, "Simulador desactivado: hay INBOUND_WEBHOOK_SECRET y no hay DASHBOARD_PASSWORD")
        require_dash(request)  # sin clave: abierto solo con DEMO_ABIERTA=1

    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request):
        if not config.env("DASHBOARD_PASSWORD"):
            return RedirectResponse("/", status_code=303)
        return templates.TemplateResponse(request, "login.html", {"error": False, "blocked": False})

    @app.post("/login")
    async def login(request: Request):
        pw = config.env("DASHBOARD_PASSWORD")
        if not pw:
            return RedirectResponse("/", status_code=303)
        ip = client_ip(request)
        if login_limiter.blocked(ip):
            return templates.TemplateResponse(request, "login.html", {"error": True, "blocked": True}, status_code=429)
        form = await request.form()
        if not hmac.compare_digest(str(form.get("password", "")), pw):
            login_limiter.fail(ip)
            return templates.TemplateResponse(request, "login.html", {"error": True, "blocked": False}, status_code=401)
        login_limiter.reset(ip)
        r = RedirectResponse("/", status_code=303)
        r.set_cookie(COOKIE, sessions.create(), httponly=True, samesite="strict", secure=is_https(request), max_age=8 * 3600)
        return r

    # ---- páginas -------------------------------------------------------
    @app.get("/", response_class=HTMLResponse, dependencies=[Depends(require_dash)])
    def dashboard(request: Request, source: str = "", business: str = "", urgency: str = "", status: str = "",
                  q: str = "", page: int = 1, s: Session = Depends(db.get_db)):
        cond = []
        for col, val in ((Lead.source, source), (Lead.business, business), (Lead.urgency, urgency), (Lead.status, status)):
            if val:
                cond.append(col == val)
        if q.strip():
            like = f"%{q.strip()}%"
            cond.append(or_(Lead.name.ilike(like), Lead.email.ilike(like), Lead.summary.ilike(like), Lead.raw_message.ilike(like)))
        total = s.scalar(select(func.count(Lead.id)).where(*cond)) or 0
        pages = max(1, -(-total // PAGE))
        page = min(max(page, 1), pages)
        leads = s.scalars(select(Lead).where(*cond).order_by(Lead.created_at.desc()).limit(PAGE).offset((page - 1) * PAGE)).all()
        return templates.TemplateResponse(request, "dashboard.html", {
            "leads": leads, "stats": stats(s), "page": page, "pages": pages, "total": total,
            "f": {"source": source, "business": business, "urgency": urgency, "status": status, "q": q}})

    @app.get("/leads/{public_id}", response_class=HTMLResponse, dependencies=[Depends(require_dash)])
    def lead_detail(public_id: str, request: Request, s: Session = Depends(db.get_db)):
        lead = s.scalar(select(Lead).where(Lead.public_id == public_id))
        if lead is None:
            raise HTTPException(404, "Lead no existe")
        return templates.TemplateResponse(request, "lead_detail.html", {"l": lead})

    @app.post("/leads/{public_id}/status", dependencies=[Depends(require_dash)])
    def set_status(public_id: str, body: StatusIn, s: Session = Depends(db.get_db)):
        lead = s.scalar(select(Lead).where(Lead.public_id == public_id))
        if lead is None:
            raise HTTPException(404, "Lead no existe")
        lead.status = body.status
        return {"public_id": public_id, "status": lead.status}

    @app.get("/form", response_class=HTMLResponse)
    def form(request: Request, biz: str = ""):
        biz = biz if biz in profiles.names() else profiles.default_id()
        return templates.TemplateResponse(request, "form.html", {"biz": biz})

    @app.get("/simulate-email", response_class=HTMLResponse, dependencies=[Depends(require_dash)])
    def simulate_page(request: Request):
        return templates.TemplateResponse(request, "simulate_email.html", {"examples": seed.load_email_examples()})

    # ---- API -----------------------------------------------------------
    @app.post("/api/leads", status_code=201, dependencies=[Depends(throttle)])
    async def create_lead(request: Request, s: Session = Depends(db.get_db)):
        data = await read_payload(request)
        try:
            body = LeadIn(**{k: v for k, v in data.items() if k in LeadIn.model_fields and v != ""})
        except ValidationError as e:
            raise HTTPException(422, json.loads(e.json()))
        lead = ingest.ingest(s, LeadDraft("form", body.business, body.name, body.email, body.message, phone=body.phone))
        return to_dict(lead)

    def _inbound(s: Session, data: dict) -> dict:
        try:
            draft = ingest.draft_from_email(data)
        except ValueError as e:
            raise HTTPException(422, str(e))
        return to_dict(ingest.ingest(s, draft))

    @app.post("/api/inbound-email", status_code=201, dependencies=[Depends(throttle)])
    async def inbound_email(request: Request, s: Session = Depends(db.get_db)):
        secret = config.env("INBOUND_WEBHOOK_SECRET")
        if secret and not hmac.compare_digest(request.headers.get("x-webhook-secret", ""), secret):
            raise HTTPException(401, "Secreto inválido")
        return _inbound(s, await read_payload(request))

    @app.post("/api/simulate-email", status_code=201, dependencies=[Depends(require_simulate), Depends(throttle)])
    async def simulate_email(request: Request, s: Session = Depends(db.get_db)):
        return _inbound(s, await read_payload(request))

    @app.post("/api/export", status_code=202, dependencies=[Depends(require_dash)])
    def export_now(s: Session = Depends(db.get_db)):
        res = ingest.safe_export(s)
        return {"csv": res.get("csv"), "sheets": res.get("sheets", {"enabled": False})}

    @app.post("/api/jobs/daily-report")
    def daily_report(request: Request, s: Session = Depends(db.get_db)):
        cron, pw = config.env("CRON_SECRET"), config.env("DASHBOARD_PASSWORD")
        header_ok = bool(cron) and hmac.compare_digest(request.headers.get("x-cron-secret", ""), cron)
        if not header_ok:
            if cron and not pw:
                raise HTTPException(401, "Secreto inválido")
            require_dash(request)  # con clave: NeedLogin -> 401; sin clave ni DEMO_ABIERTA: 503
        if not scheduler._lock.acquire(blocking=False):
            raise HTTPException(409, "Ya hay un reporte en curso")
        try:
            run = run_daily_report(s)
        finally:
            scheduler._lock.release()
        return {"leads_count": run.leads_count, "urgent_count": run.urgent_count, "emailed": run.emailed,
                "telegrammed": run.telegrammed, "artifact_path": _nombre_reporte(run.artifact_path), "body_markdown": run.body_markdown}

    @app.get("/api/stats", dependencies=[Depends(require_dash)])
    def api_stats(s: Session = Depends(db.get_db)):
        return stats(s)

    @app.get("/health")
    def health(s: Session = Depends(db.get_db)):
        n = s.scalar(select(func.count(Lead.id))) or 0
        return {"ok": True, "db": True, "llm_enabled": bool(config.env("OPENAI_API_KEY")),
                "sheets_enabled": export_sheets.enabled(), "smtp_configured": notify_email.configured(),
                "telegram_configured": notify_telegram.configured(), "leads": n}

    return app


def _nombre_reporte(ruta: str | None) -> str | None:
    """Solo 'reportes/AAAA-MM-DD.md': la ruta absoluta del servidor no se expone (queda en la base)."""
    return f"reportes/{Path(ruta).name}" if ruta else None


app = create_app()
