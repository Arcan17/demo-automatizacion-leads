from sqlalchemy import select

from app import db
from app.models import Lead
from app.seed import load_email_examples, seed_if_empty


def test_seed_loads_and_is_unique():
    with db.session_scope() as s:
        assert seed_if_empty(s) >= 6
        assert seed_if_empty(s) == 0
    with db.session_scope() as s:
        ids = [l.public_id for l in s.scalars(select(Lead))]
        assert len(ids) == len(set(ids)) >= 6


def test_email_examples():
    ids = {e["id"] for e in load_email_examples()}
    assert {"burger_evento", "burger_reclamo", "clinica_hora", "clinica_precios"} <= ids
