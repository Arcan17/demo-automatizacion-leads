import pytest

from app import ingest


def test_parse_sender():
    assert ingest.parse_sender("Camila Rojas <c@x.cl>") == ("Camila Rojas", "c@x.cl")
    assert ingest.parse_sender("juan.perez@x.cl") == ("Juan Perez", "juan.perez@x.cl")
    with pytest.raises(ValueError):
        ingest.parse_sender("sin correo")


def test_draft_mailgun_style():
    d = ingest.draft_from_email({"sender": "A B <a@b.cl>", "subject": "Hola", "body-plain": "quiero una hora"})
    assert d.source == "email" and d.email == "a@b.cl" and d.business == "clinica"


def test_draft_rejects_empty_and_bad_business():
    with pytest.raises(ValueError):
        ingest.draft_from_email({"from": "a@b.cl", "text": "  "})
    with pytest.raises(ValueError):
        ingest.draft_from_email({"from": "a@b.cl", "text": "x", "business": "otra"})
