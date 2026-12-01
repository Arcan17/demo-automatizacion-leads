import pytest

from app import classify
from app.seed import load_email_examples

EX = {e["id"]: e for e in load_email_examples()}


def rules(i):
    e = EX[i]
    return classify.classify_rules(e["business"], e["text"], e["subject"])


def test_evento():
    r = rules("burger_evento")
    assert (r.category, r.urgency) == ("pedido_evento", "alta")
    assert "40" in r.summary and "Evento" in r.summary and r.extra["personas"] == 40


def test_reclamo():
    r = rules("burger_reclamo")
    assert (r.category, r.urgency, r.sentiment) == ("reclamo", "alta", "negativo")


def test_clinica():
    assert rules("clinica_hora").category == "agenda"
    assert rules("clinica_precios").category == "precios" and rules("clinica_precios").urgency == "baja"


def test_urgencia_sin_indicacion_clinica():
    r = classify.classify_rules("clinica", "Tengo dolor fuerte, ¿tienen cupo hoy?")
    assert (r.category, r.urgency) == ("agenda", "alta") and "recepción" in r.summary


def test_proveedor_y_otro():
    assert rules("burger_proveedor").category == "proveedor"
    assert classify.classify_rules("hamburgueseria", "asdf qwerty").category == "otro"


def test_sin_clave_usa_reglas():
    assert classify.classify("clinica", "quiero una hora").classifier == "rules"


def test_llm_mockeado(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-fake")
    monkeypatch.setattr(classify, "_llm_classify", lambda *a: classify.LLMResult(
        category="agenda", urgency="alta", sentiment="neutro", summary="s", next_action="n", guests=3))
    r = classify.classify("clinica", "hola")
    assert r.classifier == "llm" and r.extra == {"personas": 3}


def test_llm_categoria_invalida_o_error_cae_a_reglas(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-fake")
    monkeypatch.setattr(classify, "_llm_classify", lambda *a: classify.LLMResult(
        category="inventada", urgency="baja", sentiment="neutro", summary="s", next_action="n"))
    assert classify.classify("clinica", "quiero una hora").classifier == "rules"

    def boom(*a):
        raise RuntimeError("red")
    monkeypatch.setattr(classify, "_llm_classify", boom)
    assert classify.classify("clinica", "quiero una hora").classifier == "rules"
