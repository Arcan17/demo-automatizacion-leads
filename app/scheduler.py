from __future__ import annotations

import logging
import threading

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from . import config, db
from .report import run_daily_report

log = logging.getLogger(__name__)
_lock = threading.Lock()


def job() -> None:
    if not _lock.acquire(blocking=False):
        log.info("Reporte ya en curso; se omite")
        return
    try:
        with db.session_scope() as s:
            run_daily_report(s)
    except Exception:  # noqa: BLE001
        log.exception("Falló el reporte diario")
    finally:
        _lock.release()


def start() -> BackgroundScheduler | None:
    if not config.flag("SCHEDULER_ENABLED", "1"):
        return None
    sch = BackgroundScheduler(timezone=config.timezone())
    sch.add_job(job, CronTrigger(hour=config.int_env("DAILY_REPORT_HOUR", 9),
                                 minute=config.int_env("DAILY_REPORT_MINUTE", 0), timezone=config.timezone()),
                id="daily_report", replace_existing=True, max_instances=1, coalesce=True)
    sch.start()
    return sch
