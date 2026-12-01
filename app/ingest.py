"""Pipeline unico: normaliza -> clasifica -> persiste -> exporta."""
from __future__ import annotations

import logging
import secrets
from email.utils import parseaddr

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import classify, export_csv, export_sheets
from .models import Lead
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
    t = text.lower()
    return "hamburgueseria" if any(w in t for w in ("burger", "hamburg", "catering", "papas", "pedido", "evento")) else "clinica"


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
    if biz not in ("clinica", "hamburgueseria"):
        raise ValueError("business inválido")
    return LeadDraft("email", biz, name, addr, text.strip(), subject=subject[:300] or None)


def ingest(session: Session, d: LeadDraft, export: bool = True) -> Lead:
    c = classify.classify(d.business, d.message, d.subject)
    lead = Lead(public_id=new_public_id(session), source=d.source, business=d.business, name=d.name,
                email=d.email, phone=d.phone, subject=d.subject, raw_message=d.message,
                category=c.category, urgency=c.urgency, sentiment=c.sentiment, summary=c.summary,
                next_action=c.next_action, status="nuevo", classifier=c.classifier, extra=c.extra or None)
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
