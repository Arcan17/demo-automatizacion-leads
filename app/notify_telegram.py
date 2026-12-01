from __future__ import annotations

import logging

import httpx

from . import config

log = logging.getLogger(__name__)


def configured() -> bool:
    return bool(config.env("TELEGRAM_BOT_TOKEN") and config.env("TELEGRAM_CHAT_ID"))


def split_text(text: str, limit: int = 4000) -> list[str]:
    parts, cur = [], ""
    for line in text.splitlines(keepends=True):
        while len(line) > limit:
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(line[:limit])
            line = line[limit:]
        if len(cur) + len(line) > limit:
            parts.append(cur)
            cur = ""
        cur += line
    if cur:
        parts.append(cur)
    return parts


def send_telegram(text: str) -> bool:
    if not configured():
        return False
    url = f"https://api.telegram.org/bot{config.env('TELEGRAM_BOT_TOKEN')}/sendMessage"
    try:
        for part in split_text(text):
            r = httpx.post(url, json={"chat_id": config.env("TELEGRAM_CHAT_ID"), "text": part}, timeout=10)
            r.raise_for_status()
        return True
    except Exception:  # noqa: BLE001
        log.warning("Falló el envío a Telegram", exc_info=True)
        return False
