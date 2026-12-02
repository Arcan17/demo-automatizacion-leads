"""Carga de leads de ejemplo: python -m app.seed"""
from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import config, db, profiles
from .models import Lead, utcnow

SEEDS = config.BASE_DIR / "data" / "seeds"


def seed_if_empty(session: Session) -> int:
    if session.scalar(select(func.count(Lead.id))):
        return 0
    now = utcnow()
    items = json.loads((SEEDS / "leads.json").read_text(encoding="utf-8"))
    for i, it in enumerate(items, 1):
        ago = it.pop("hours_ago", 24)
        session.add(Lead(public_id=f"L-S{i:03d}", status="nuevo", classifier="rules",
                         created_at=now - timedelta(hours=ago), updated_at=now - timedelta(hours=ago),
                         extra=it.pop("extra", None), **it))
    session.flush()
    return len(items)


def load_email_examples() -> list[dict]:
    out = []
    for p in sorted((SEEDS / "emails").glob("*.txt")):
        head, _, body = p.read_text(encoding="utf-8").partition("\n\n")
        meta = {k.strip().lower(): v.strip() for k, _, v in (l.partition(":") for l in head.splitlines())}
        out.append({"id": p.stem, "from": meta.get("from", ""), "subject": meta.get("subject", ""),
                    "business": meta.get("business") or profiles.default_id(), "text": body.strip()})
    return out


if __name__ == "__main__":
    db.init_db()
    with db.session_scope() as s:
        n = seed_if_empty(s)
    print(f"Leads de ejemplo cargados: {n}")
