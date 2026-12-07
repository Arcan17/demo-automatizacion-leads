from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from . import config
from .export_csv import COLUMNS, rows

log = logging.getLogger(__name__)


def enabled() -> bool:
    return bool(config.env("GOOGLE_SERVICE_ACCOUNT_JSON") and config.env("GOOGLE_SHEET_ID"))


def export_sheets(session: Session) -> dict:
    if not enabled():
        return {"enabled": False}
    try:
        import gspread  # solo si hay credenciales

        gc = gspread.service_account(filename=config.env("GOOGLE_SERVICE_ACCOUNT_JSON"))
        sh = gc.open_by_key(config.env("GOOGLE_SHEET_ID"))
        title = config.env("GOOGLE_SHEET_WORKSHEET", "Leads")
        try:
            ws = sh.worksheet(title)
        except gspread.WorksheetNotFound:
            ws = sh.add_worksheet(title=title, rows=1000, cols=len(COLUMNS))
        data = [COLUMNS] + [[r[c] for c in COLUMNS] for r in rows(session)]
        ws.clear()
        # raw=True (RAW): Sheets guarda el texto tal cual y nunca lo evalúa como fórmula.
        # No se usa el apóstrofo del CSV porque en modo RAW quedaría visible en la celda.
        ws.update(values=data, range_name="A1", raw=True)
        return {"enabled": True, "spreadsheet_id": config.env("GOOGLE_SHEET_ID"), "rows": len(data) - 1}
    except Exception as e:  # noqa: BLE001
        log.warning("Export a Sheets falló", exc_info=True)
        return {"enabled": True, "error": str(e)}
