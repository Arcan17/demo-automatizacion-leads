"""Cliente nuevo = un JSON nuevo en data/businesses/, sin tocar app/."""
import shutil

import pytest

from app import classify, config, profiles


@pytest.fixture()
def acme(tmp_path, monkeypatch):
    shutil.copy(config.BASE_DIR / "data" / "businesses" / "_template.json", tmp_path / "contador.json")
    monkeypatch.setenv("BUSINESSES_DIR", str(tmp_path))
    profiles.reset()
    yield "contador"
    monkeypatch.undo()
    profiles.reset()


def test_new_business_classifies_by_json_rules(acme):
    c = classify.classify_rules(acme, "Necesito una cotizacion para mañana")
    assert (c.category, c.urgency) == ("cotizacion", "alta")
    assert classify.classify_rules(acme, "Me parece pesimo el servicio").category == "reclamo"
    assert classify.classify_rules(acme, "abc").category == "otro"
    assert "cotizacion" in classify.allowed_categories(acme)


def test_new_business_in_form_api_and_dashboard(acme, client):
    assert "Nombre del Negocio Ejemplo" in client.get(f"/form?biz={acme}").text
    r = client.post("/api/leads", json={"name": "Ana", "email": "ana@ejemplo.cl", "business": acme,
                                        "message": "Quiero un presupuesto"})
    assert r.status_code == 201
    assert r.json()["category"] == "cotizacion"
    assert client.post("/api/leads", json={"name": "Ana", "email": "ana@ejemplo.cl", "business": "nope",
                                           "message": "hola"}).status_code == 422


def test_bad_profile_fails_loudly(tmp_path, monkeypatch):
    (tmp_path / "malo.json").write_text('{"name": "X", "rules": [{"category": "zzz", "urgency": "baja", "all": ["a"], "summary": "", "action": ""}]}')
    monkeypatch.setenv("BUSINESSES_DIR", str(tmp_path))
    profiles.reset()
    try:
        with pytest.raises(ValueError):
            profiles.load_all()
    finally:
        monkeypatch.undo()
        profiles.reset()
