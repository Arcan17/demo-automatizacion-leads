from __future__ import annotations

import csv
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .models import Lead

# Textos que Excel/LibreOffice interpretarían como fórmula al abrir el CSV (inyección de
# fórmulas): llegan desde el formulario público, así que se anteponen con un apóstrofo.
_PELIGROSOS = ("=", "+", "-", "@", "\t", "\r")

COLUMNS = ["public_id", "created_at", "source", "business", "name", "email", "phone", "category",
           "urgency", "sentiment", "status", "summary", "next_action"]


def rows(session: Session) -> list[dict]:
    leads = session.scalars(select(Lead).order_by(Lead.created_at, Lead.id)).all()
    return [{c: ("" if getattr(l, c) is None else (getattr(l, c).isoformat() if c == "created_at" else getattr(l, c)))
             for c in COLUMNS} for l in leads]


def celda_segura(valor):
    if isinstance(valor, str) and valor.startswith(_PELIGROSOS):
        return "'" + valor
    return valor


def export_csv(session: Session) -> Path:
    """Reescribe el snapshot completo (idempotente)."""
    path = config.exports_dir() / "leads.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows({c: celda_segura(v) for c, v in r.items()} for r in rows(session))
    return path
