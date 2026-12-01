from app import db, notify_email, notify_telegram, report


def test_report_endpoint_mentions_urgent_and_creates_file(seeded, tmp_path):
    r = seeded.post("/api/jobs/daily-report")
    assert r.status_code == 200
    j = r.json()
    assert "Camila Rojas" in j["body_markdown"] and "Felipe Araya" in j["body_markdown"]
    assert j["urgent_count"] >= 3 and not j["emailed"] and not j["telegrammed"]
    files = list((tmp_path / "exports" / "reportes").glob("*.md"))
    assert len(files) == 1 and "Camila" in files[0].read_text(encoding="utf-8")


def test_notifiers_called_when_configured(seeded, monkeypatch):
    sent = {}
    monkeypatch.setattr(notify_email, "send_email", lambda s, b: sent.setdefault("mail", True))
    monkeypatch.setattr(notify_telegram, "send_telegram", lambda t: sent.setdefault("tg", True))
    r = seeded.post("/api/jobs/daily-report").json()
    assert sent == {"mail": True, "tg": True} and r["emailed"] and r["telegrammed"]


def test_send_false_and_no_smtp():
    with db.session_scope() as s:
        run = report.run_daily_report(s, send=False)
        assert run.artifact_path and not run.emailed
    assert notify_email.send_email("a", "b") is False
    assert notify_telegram.send_telegram("x") is False


def test_telegram_split():
    parts = notify_telegram.split_text("\n".join(["x" * 100] * 100), limit=4000)
    assert len(parts) >= 3 and all(len(p) <= 4000 for p in parts)
    assert "".join(parts).count("x") == 10000


def test_cron_secret(seeded, monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "k")
    assert seeded.post("/api/jobs/daily-report").status_code == 401
    assert seeded.post("/api/jobs/daily-report", headers={"X-Cron-Secret": "k"}).status_code == 200
