import csv

from app import db, export_sheets
from app.export_csv import COLUMNS


def test_post_export_writes_csv(seeded, tmp_path):
    r = seeded.post("/api/export")
    assert r.status_code == 202
    rows = list(csv.DictReader(open(tmp_path / "exports" / "leads.csv", encoding="utf-8")))
    assert list(rows[0].keys()) == COLUMNS
    assert any(x["name"] == "Camila Rojas" and x["category"] == "pedido_evento" for x in rows)
    assert r.json()["sheets"] == {"enabled": False}


def test_ingest_updates_csv(client, tmp_path):
    client.post("/api/leads", json={"name": "Zoe", "email": "z@x.cl", "message": "hola"})
    assert "Zoe" in (tmp_path / "exports" / "leads.csv").read_text(encoding="utf-8")


def test_sheets_disabled_does_not_raise():
    with db.session_scope() as s:
        assert export_sheets.export_sheets(s) == {"enabled": False}


def test_sheets_mocked(seeded, monkeypatch):
    import sys
    import types
    calls = {}

    class WS:
        def clear(self): calls["cleared"] = True
        def update(self, values, range_name, raw): calls["rows"], calls["raw"] = len(values), raw

    class SH:
        def worksheet(self, t): return WS()

    fake = types.SimpleNamespace(service_account=lambda filename: types.SimpleNamespace(open_by_key=lambda k: SH()),
                                 WorksheetNotFound=Exception)
    monkeypatch.setitem(sys.modules, "gspread", fake)
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", "/tmp/x.json")
    monkeypatch.setenv("GOOGLE_SHEET_ID", "abc")
    with db.session_scope() as s:
        res = export_sheets.export_sheets(s)
    assert res["enabled"] and res["rows"] >= 6 and calls["cleared"]
    assert calls["raw"] is True  # modo RAW: Sheets no evalúa textos del formulario como fórmulas
