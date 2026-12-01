from app import scheduler

H = {"X-Dashboard-Password": "dash-pw"}
LEAD = {"name": "Ana", "email": "ana@ejemplo.cl", "message": "hola"}


def test_open_by_default(seeded):
    assert seeded.get("/").status_code == 200 and seeded.get("/api/stats").status_code == 200


def test_protected_routes_when_password_set(seeded, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "dash-pw")
    r = seeded.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert seeded.get("/leads/L-S001", follow_redirects=False).status_code == 303
    for method, path in [("get", "/api/stats"), ("post", "/api/export"), ("post", "/leads/L-S001/status"),
                         ("post", "/api/simulate-email"), ("post", "/api/jobs/daily-report")]:
        assert getattr(seeded, method)(path, **({"json": {"status": "nuevo"}} if "status" in path else {})).status_code == 401, path
    # publico
    assert seeded.get("/form").status_code == 200 and seeded.get("/health").status_code == 200
    assert seeded.post("/api/leads", json=LEAD).status_code == 201
    assert seeded.get("/api/stats", headers=H).status_code == 200


def test_login_flow_and_cookie(seeded, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "dash-pw")
    assert seeded.post("/login", data={"password": "mala"}).status_code == 401
    r = seeded.post("/login", data={"password": "dash-pw"}, follow_redirects=False)
    assert r.status_code == 303
    page = seeded.get("/", follow_redirects=False)
    assert page.status_code == 200 and "Central de leads" in page.text
    assert seeded.post("/api/jobs/daily-report").status_code == 200


def test_cookie_flags_under_https_proxy(seeded, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "dash-pw")
    r = seeded.post("/login", data={"password": "dash-pw"}, headers={"X-Forwarded-Proto": "https"}, follow_redirects=False)
    sc = r.headers["set-cookie"].lower()
    assert "secure" in sc and "httponly" in sc and "samesite=strict" in sc


def test_login_lockout(seeded, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "dash-pw")
    for _ in range(5):
        assert seeded.post("/login", data={"password": "mala"}).status_code == 401
    assert seeded.post("/login", data={"password": "dash-pw"}).status_code == 429
    assert seeded.get("/api/stats", headers=H).status_code == 429


def test_simulator_disabled_with_secret_and_no_password(client, monkeypatch):
    monkeypatch.setenv("INBOUND_WEBHOOK_SECRET", "s")
    assert client.post("/api/simulate-email", json={"from": "a@b.cl", "text": "x"}).status_code == 403


def test_simulator_needs_login_with_password(client, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "dash-pw")
    body = {"from": "a@b.cl", "text": "x"}
    assert client.post("/api/simulate-email", json=body).status_code == 401
    assert client.post("/api/simulate-email", json=body, headers=H).status_code == 201


def test_cron_secret_still_works_with_password(seeded, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "dash-pw")
    monkeypatch.setenv("CRON_SECRET", "k")
    assert seeded.post("/api/jobs/daily-report", headers={"X-Cron-Secret": "k"}).status_code == 200
    assert seeded.post("/api/jobs/daily-report", headers={"X-Cron-Secret": "x"}).status_code == 401


def test_report_conflict_when_running(seeded):
    assert scheduler._lock.acquire(blocking=False)
    try:
        assert seeded.post("/api/jobs/daily-report").status_code == 409
    finally:
        scheduler._lock.release()
    assert seeded.post("/api/jobs/daily-report").status_code == 200


def test_bad_content_length_is_400(client):
    r = client.post("/api/leads", content=b"{}", headers={"content-type": "application/json", "content-length": "abc"})
    assert r.status_code in (400, 422)


def test_rate_limit_public_endpoints(make_client_rl):
    c = make_client_rl
    for _ in range(3):
        assert c.post("/api/leads", json=LEAD).status_code == 201
    assert c.post("/api/leads", json=LEAD).status_code == 429
