from __future__ import annotations

import csv
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .models import Lead

COLUMNS = ["public_id", "created_at", "source", "business", "name", "email", "phone", "category",
           "urgency", "sentiment", "status", "summary", "next_action"]


def rows(session: Session) -> list[dict]:
    leads = session.scalars(select(Lead).order_by(Lead.created_at, Lead.id)).all()
    return [{c: ("" if getattr(l, c) is None else (getattr(l, c).isoformat() if c == "created_at" else getattr(l, c)))
             for c in COLUMNS} for l in leads]


def export_csv(session: Session) -> Path:
    """Reescribe el snapshot completo (idempotente)."""
    path = config.exports_dir() / "leads.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows(session))
    return path
