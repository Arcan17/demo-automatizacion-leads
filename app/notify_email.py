from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from . import config

log = logging.getLogger(__name__)


def configured() -> bool:
    return bool(config.env("SMTP_HOST") and config.env("SMTP_TO"))


def send_email(subject: str, body: str) -> bool:
    if not configured():
        log.info("SMTP no configurado; el reporte queda solo en archivo")
        return False
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, config.env("SMTP_FROM", "reportes@ejemplo.local"), config.env("SMTP_TO")
    msg.set_content(body)
    try:
        with smtplib.SMTP(config.env("SMTP_HOST"), config.int_env("SMTP_PORT", 587), timeout=15) as s:
            s.starttls()
            if config.env("SMTP_USER"):
                s.login(config.env("SMTP_USER"), config.env("SMTP_PASSWORD"))
            s.send_message(msg)
        return True
    except Exception:  # noqa: BLE001
        log.warning("Falló el envío SMTP", exc_info=True)
        return False
