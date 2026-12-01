from app import classify


def test_demora_question_is_not_a_complaint():
    r = classify.classify_rules("clinica", "Hola, ¿cuánto demora la evaluación de ortodoncia?")
    assert r.category != "reclamo" and r.urgency != "alta" and r.sentiment == "neutro"


def test_sale_does_not_mean_price():
    assert classify.classify_rules("clinica", "¿A qué hora sale el último turno?").category != "precios"
    assert classify.classify_rules("clinica", "¿Cuánto sale una limpieza?").category == "precios"


def test_positive_sentiment_possible():
    assert classify.classify_rules("hamburgueseria", "El pedido llegó perfecto, excelente servicio").sentiment == "positivo"
