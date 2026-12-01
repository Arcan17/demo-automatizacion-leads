def test_dashboard_shows_seed_and_banner(seeded):
    html = seeded.get("/").text
    assert "María Pérez" in html and "DATOS FICTICIOS" in html and "Urgentes nuevos" in html


def test_filter_urgency(seeded):
    html = seeded.get("/?urgency=alta").text
    assert "Felipe Araya" in html and "María Pérez" not in html
    assert "Distribuidora Ejemplo" in seeded.get("/?business=hamburgueseria&source=email").text
    assert "María Pérez" not in seeded.get("/?business=hamburgueseria").text


def test_status_persists_and_filters(seeded):
    assert seeded.post("/leads/L-S001/status", json={"status": "contactado"}).json()["status"] == "contactado"
    assert "María Pérez" in seeded.get("/?status=contactado").text
    assert "María Pérez" not in seeded.get("/?status=nuevo").text
    assert seeded.post("/leads/L-S001/status", json={"status": "xx"}).status_code == 422
    assert seeded.post("/leads/NOPE/status", json={"status": "nuevo"}).status_code == 404


def test_detail_and_pages(seeded):
    d = seeded.get("/leads/L-S007")
    assert d.status_code == 200 and "Cotizar catering para 40 personas" in d.text
    assert seeded.get("/leads/NOPE").status_code == 404
    for p in ("/form", "/form?biz=hamburgueseria", "/simulate-email"):
        r = seeded.get(p)
        assert r.status_code == 200 and "DATOS FICTICIOS" in r.text
    assert "Cargar ejemplo: burger_evento" in seeded.get("/simulate-email").text


def test_stats_and_health(seeded):
    s = seeded.get("/api/stats").json()
    assert s["total"] >= 6 and s["urgent_new"] >= 3 and s["by_source"]["form"] >= 1
    h = seeded.get("/health").json()
    assert h["ok"] and h["leads"] >= 6 and not h["llm_enabled"] and not h["sheets_enabled"]
    assert not h["smtp_configured"] and not h["telegram_configured"]


def test_pagination(client):
    for i in range(25):
        client.post("/api/leads", json={"name": f"N{i}", "email": "a@b.cl", "message": "hola"})
    assert "página 2 de 2" in client.get("/?page=2").text
