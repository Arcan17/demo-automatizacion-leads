from sqlalchemy import select

from app import db
from app.models import Lead
from app.seed import load_email_examples


def test_form_json_201_persists(client):
    r = client.post("/api/leads", json={"name": "Ana", "email": "ana@ejemplo.cl", "message": "Quiero una hora para limpieza"})
    assert r.status_code == 201
    j = r.json()
    assert j["category"] == "agenda" and j["public_id"].startswith("L-")
    with db.session_scope() as s:
        l = s.scalar(select(Lead).where(Lead.public_id == j["public_id"]))
        assert l.classifier == "rules" and l.source == "form" and l.status == "nuevo"


def test_form_urlencoded(client):
    r = client.post("/api/leads", data={"name": "Ana", "email": "ana@ejemplo.cl", "message": "hola", "phone": ""})
    assert r.status_code == 201


def test_422(client):
    assert client.post("/api/leads", json={"name": "A", "email": "malo", "message": "x"}).status_code == 422
    assert client.post("/api/leads", json={"name": "A", "email": "a@b.cl", "message": "  "}).status_code == 422
    assert client.post("/api/leads", json={"name": "A", "email": "a@b.cl"}).status_code == 422


def test_body_too_large(client):
    assert client.post("/api/leads", json={"name": "A", "email": "a@b.cl", "message": "x" * 200_000}).status_code == 413


def test_inbound_evento(client):
    e = next(x for x in load_email_examples() if x["id"] == "burger_evento")
    r = client.post("/api/inbound-email", json={"from": e["from"], "subject": e["subject"], "text": e["text"], "business": e["business"]})
    assert r.status_code == 201
    j = r.json()
    assert (j["category"], j["urgency"], j["source"]) == ("pedido_evento", "alta", "email")
    assert "40" in j["summary"]


def test_inbound_secret(client, monkeypatch):
    monkeypatch.setenv("INBOUND_WEBHOOK_SECRET", "s3")
    body = {"from": "a@b.cl", "subject": "x", "text": "hola"}
    assert client.post("/api/inbound-email", json=body).status_code == 401
    assert client.post("/api/inbound-email", json=body, headers={"X-Webhook-Secret": "s3"}).status_code == 201
    assert client.post("/api/simulate-email", json=body).status_code == 403


def test_inbound_422(client):
    assert client.post("/api/inbound-email", json={"from": "mal", "text": "x"}).status_code == 422
    assert client.post("/api/inbound-email", content=b"[1]", headers={"content-type": "application/json"}).status_code == 400
