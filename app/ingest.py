"""Pipeline unico: normaliza -> clasifica -> persiste -> exporta."""
from __future__ import annotations

import logging
import secrets
from datetime import timedelta
from email.utils import parseaddr

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import classify, export_csv, export_sheets, profiles
from .models import Lead, utcnow
from .schemas import EMAIL_RE, LeadDraft

log = logging.getLogger(__name__)


def new_public_id(session: Session) -> str:
    for _ in range(20):
        pid = "L-" + secrets.token_hex(2).upper()
        if session.scalar(select(Lead.id).where(Lead.public_id == pid)) is None:
            return pid
    return "L-" + secrets.token_hex(4).upper()


def parse_sender(raw: str) -> tuple[str, str]:
    name, addr = parseaddr(raw or "")
    addr = addr.strip()
    if not EMAIL_RE.match(addr):
        raise ValueError("remitente inválido")
    return (name.strip() or addr.split("@")[0].replace(".", " ").title()), addr


def guess_business(text: str) -> str:
    return profiles.guess(text)


def draft_from_email(payload: dict) -> LeadDraft:
    sender = payload.get("from") or payload.get("sender") or ""
    text = payload.get("text") or payload.get("body-plain") or ""
    subject = payload.get("subject") or ""
    if not str(text).strip():
        raise ValueError("mensaje vacío")
    if len(text) > 20000:
        raise ValueError("mensaje demasiado largo")
    name, addr = parse_sender(sender)
    biz = payload.get("business") or guess_business(f"{subject} {text}")
    if biz not in profiles.names():
        raise ValueError("business inválido")
    return LeadDraft("email", biz, name, addr, text.strip(), subject=subject[:300] or None)


VENTANA_DUPLICADO = timedelta(hours=24)


def posible_duplicado(session: Session, email: str, business: str, category: str) -> str | None:
    """Lead anterior de la misma persona (mismo correo, sin distinguir mayúsculas), mismo negocio
    y misma categoría en las últimas 24 h. No se descarta nada: solo se marca para que una
    persona decida y para que el reporte no cuente dos veces el mismo urgente."""
    anterior = session.scalar(
        select(Lead.public_id).where(
            func.lower(Lead.email) == email.lower(), Lead.business == business, Lead.category == category,
            Lead.status != "descartado", Lead.created_at >= utcnow() - VENTANA_DUPLICADO,
        ).order_by(Lead.created_at).limit(1))
    return anterior


def ingest(session: Session, d: LeadDraft, export: bool = True) -> Lead:
    c = classify.classify(d.business, d.message, d.subject)
    extra = dict(c.extra or {})
    if (original := posible_duplicado(session, d.email, d.business, c.category)):
        extra["posible_duplicado_de"] = original
    lead = Lead(public_id=new_public_id(session), source=d.source, business=d.business, name=d.name,
                email=d.email, phone=d.phone, subject=d.subject, raw_message=d.message,
                category=c.category, urgency=c.urgency, sentiment=c.sentiment, summary=c.summary,
                next_action=c.next_action, status="nuevo", classifier=c.classifier, extra=extra or None)
    session.add(lead)
    session.flush()
    if export:
        session.commit()
        safe_export(session)
    return lead


def safe_export(session: Session) -> dict:
    res: dict = {}
    try:
        res["csv"] = str(export_csv.export_csv(session))
        res["sheets"] = export_sheets.export_sheets(session)
    except Exception:  # noqa: BLE001
        log.warning("Export falló (no bloquea el ingest)", exc_info=True)
    return res
