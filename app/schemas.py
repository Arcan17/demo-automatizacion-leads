from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field, field_validator

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass
class LeadDraft:
    source: str
    business: str
    name: str
    email: str
    message: str
    phone: str | None = None
    subject: str | None = None


@dataclass
class Classification:
    category: str
    urgency: str
    sentiment: str
    summary: str
    next_action: str
    classifier: str = "rules"
    extra: dict = field(default_factory=dict)


class LeadIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    message: str = Field(min_length=1, max_length=5000)
    business: str | None = Field(default=None, validate_default=True)

    @field_validator("business")
    @classmethod
    def _business(cls, v: str | None) -> str:
        from . import profiles
        if v is None or v == "":
            return profiles.default_id()
        if v not in profiles.names():
            raise ValueError("negocio inválido")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip()
        if not EMAIL_RE.match(v):
            raise ValueError("correo inválido")
        return v

    @field_validator("name", "message")
    @classmethod
    def _nonblank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("no puede estar vacío")
        return v.strip()


class StatusIn(BaseModel):
    status: Literal["nuevo", "en_revision", "contactado", "descartado"]
