"""Reporte diario. Ventana documentada: las ultimas 24 horas hasta 'now'."""
from __future__ import annotations

import logging
from collections import Counter
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config, notify_email, notify_telegram, profiles
from .models import Lead, ReportRun, utcnow

log = logging.getLogger(__name__)


def build(session: Session, start: datetime, end: datetime) -> tuple[str, dict]:
    tz = ZoneInfo(config.timezone())
    leads = session.scalars(select(Lead).where(Lead.created_at >= start, Lead.created_at < end)
                            .order_by(Lead.created_at.desc())).all()
    duplicados = [l for l in leads if (l.extra or {}).get("posible_duplicado_de")]
    urgent = [l for l in leads if l.urgency == "alta" and l.status != "descartado" and l not in duplicados]
    rest = [l for l in leads if l not in urgent and l not in duplicados]
    local_end = end.replace(tzinfo=timezone.utc).astimezone(tz)
    out = [f"# Reporte de leads — {local_end:%d-%m-%Y}", "",
           f"> {config.FICTION_BANNER}", "",
           f"Ventana: últimas 24 horas (hasta {local_end:%d-%m-%Y %H:%M} {config.timezone()}).", "",
           f"**Leads en las últimas 24 h:** {len(leads)} · **Urgentes:** {len(urgent)}", "", "## Urgentes", ""]
    if urgent:
        for l in urgent:
            out.append(f"- **{l.name}** ({profiles.names().get(l.business, l.business)}, {l.category}): "
                       f"{l.summary} → _{l.next_action}_ [{l.public_id}]")
    else:
        out.append("- Sin urgentes.")
    out += ["", "## Por categoría", ""]
    cats = Counter(l.category for l in leads)
    out += [f"- {c}: {n}" for c, n in cats.most_common()] or ["- Sin leads en la ventana."]
    out += ["", "## Otros leads nuevos", ""]
    out += [f"- {l.name} — {l.category} ({l.urgency}): {l.summary[:100]} [{l.public_id}]" for l in rest] or ["- Ninguno."]
    if duplicados:
        out += ["", "## Posibles duplicados (no se cuentan arriba)", ""]
        out += [f"- {l.public_id} repite a {l.extra['posible_duplicado_de']} ({l.name}, {l.category})" for l in duplicados]
    return "\n".join(out) + "\n", {"leads": len(leads), "urgent": len(urgent)}


def run_daily_report(session: Session, now: datetime | None = None, send: bool = True) -> ReportRun:
    end = now or utcnow()
    start = end - timedelta(hours=24)
    body, stats = build(session, start, end)
    day = end.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(config.timezone())).strftime("%Y-%m-%d")
    folder = config.exports_dir() / "reportes"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{day}.md"
    path.write_text(body, encoding="utf-8")
    emailed = telegrammed = False
    if send:
        emailed = notify_email.send_email(f"Reporte de leads {day} (demo ficticia)", body)
        telegrammed = notify_telegram.send_telegram(body)
    run = ReportRun(period_start=start, period_end=end, leads_count=stats["leads"], urgent_count=stats["urgent"],
                    body_markdown=body, emailed=emailed, telegrammed=telegrammed, artifact_path=str(path))
    session.add(run)
    session.flush()
    return run
