"""Clasificador: reglas (sin red) + LLM estructurado opcional con fallback a reglas."""
from __future__ import annotations

import logging
import re
from typing import Literal

from pydantic import BaseModel

from . import config
from .schemas import Classification
from .textutil import normalize

log = logging.getLogger(__name__)

from . import profiles

COMPLAINT = r"(reclam\w*|queja\w*|frio|falto|enojad\w*|molest\w*|devolver|devolucion|no funciona|pesim\w*)"
DAY_CUE = r"(hoy|manana|lunes|martes|miercoles|jueves|viernes|sabado|domingo|este fin de semana)"


def allowed_categories(business: str) -> list[str]:
    return profiles.allowed_categories(business)


def _has(text: str, pattern: str) -> bool:
    return re.search(rf"\b{pattern}\b", text) is not None


def _persons(text: str) -> int | None:
    m = re.search(r"(\d{1,4})\s*(personas|invitados|pax|comensales)", text)
    if m:
        return int(m.group(1))
    nums = [int(n) for n in re.findall(r"(?<![\d:.$])\b(\d{2,4})\b(?![:\d.])", text)]
    nums = [n for n in nums if n >= 10]
    return nums[0] if nums else None


def _trim(msg: str, n: int = 300) -> str:
    msg = re.sub(r"\s+", " ", msg).strip()
    return msg if len(msg) <= n else msg[: n - 1].rstrip() + "…"


def _rule_matches(rule: dict, t: str, raw: str, persons: int | None) -> bool:
    if rule.get("min_persons") and not (persons and persons >= rule["min_persons"]):
        return False
    pats = rule.get("all", [])
    if rule.get("or_question") and "?" in raw:
        return all(_has(t, x) for x in pats[1:])
    return bool(pats) and all(_has(t, x) for x in pats)


def classify_rules(business: str, message: str, subject: str | None = None) -> Classification:
    raw = f"{subject or ''} {message}"
    t = normalize(raw)
    prof = profiles.get(business) or profiles.get(profiles.default_id())
    negative = _has(t, prof.get("complaint", COMPLAINT))
    sentiment = "negativo" if negative else ("positivo" if _has(t, r"(excelente|perfect\w*|felicit\w*|genial|encant\w*|muy buen\w*)") else "neutro")
    persons = _persons(t)
    day = re.search(rf"\b{DAY_CUE}\b", t)
    extra: dict = {}

    if negative:
        category, urgency = "reclamo", "alta"
        action = "Contactar al cliente hoy para resolver el reclamo y registrar lo ocurrido."
        summary = f"Reclamo: {_trim(message, 220)}"
    else:
        rule = next((r for r in prof["rules"] if _rule_matches(r, t, raw, persons)), prof["fallback"])
        category, urgency = rule["category"], rule["urgency"]
        if day and rule.get("urgency_if_day"):
            urgency = rule["urgency_if_day"]
        vals = {"persons": persons, "day": day.group(1) if day else None}
        extra = {k: vals[v] for k, v in rule.get("capture", {}).items() if vals.get(v)}
        fmt = {"msg": _trim(message, rule.get("trim", 220)), "persons": persons, "day": vals["day"],
               "when": f" {vals['day']}" if vals["day"] else ""}
        summary, action = rule["summary"].format(**fmt), rule["action"].format(**fmt)
        for key, spec in prof["extract"].items():
            if category in spec.get("categories", []):
                m = re.search(rf"\b{spec['regex']}\b", t)
                if m:
                    extra[key] = m.group(1)
    return Classification(category, urgency, sentiment, summary, action, "rules", extra)


# ---- LLM ---------------------------------------------------------------
class LLMResult(BaseModel):
    category: str
    urgency: Literal["baja", "media", "alta"]
    sentiment: Literal["positivo", "neutro", "negativo"]
    summary: str
    next_action: str
    guests: int | None = None
    date_text: str | None = None
    treatment: str | None = None


SYSTEM = (
    "Eres un asistente que clasifica consultas de clientes de una pyme chilena FICTICIA. Responde en español de Chile. "
    "No inventes datos que no estén en el mensaje. {ctx} Usa SOLO estas categorías: {cats}. "
    "El resumen tiene 2-3 líneas máximo y next_action es una acción concreta para el equipo."
)


def _llm_classify(business: str, message: str, subject: str | None) -> LLMResult:
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_openai import ChatOpenAI

    llm = ChatOpenAI(model=config.env("OPENAI_MODEL", "gpt-4o-mini"), api_key=config.env("OPENAI_API_KEY"),
                     temperature=0).with_structured_output(LLMResult)
    prompt = ChatPromptTemplate.from_messages([("system", SYSTEM), ("human", "Negocio: {biz}\nAsunto: {subject}\nMensaje:\n{message}")])
    return (prompt | llm).invoke({"cats": ", ".join(allowed_categories(business)), "biz": business,
                                  "ctx": (profiles.get(business) or {}).get("llm_context", ""),
                                  "subject": subject or "", "message": message})


def classify(business: str, message: str, subject: str | None = None) -> Classification:
    if config.env("OPENAI_API_KEY"):
        try:
            r = _llm_classify(business, message, subject)
            if r.category in allowed_categories(business):
                extra = {k: v for k, v in {"personas": r.guests, "fecha": r.date_text,
                                           "tratamiento": r.treatment}.items() if v}
                return Classification(r.category, r.urgency, r.sentiment, r.summary.strip(),
                                      r.next_action.strip(), "llm", extra)
            log.warning("LLM devolvió categoría fuera de taxonomía: %s", r.category)
        except Exception:  # noqa: BLE001
            log.warning("LLM falló; se usan reglas", exc_info=True)
    return classify_rules(business, message, subject)
