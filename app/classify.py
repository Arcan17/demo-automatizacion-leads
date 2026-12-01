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

COMMON = ["informacion", "reclamo", "otro"]
TAXONOMY = {
    "clinica": ["agenda", "informacion", "precios", "reclamo", "otro"],
    "hamburgueseria": ["pedido_evento", "pedido_normal", "proveedor", "reclamo", "trabajo", "otro"],
}

COMPLAINT = r"(reclam\w*|queja\w*|frio|falto|enojad\w*|molest\w*|devolver|devolucion|no funciona|pesim\w*)"
URGENT_CLINIC = r"(urgenci\w*|dolor|hoy|cupo hoy)"
DAY_CUE = r"(hoy|manana|lunes|martes|miercoles|jueves|viernes|sabado|domingo|este fin de semana)"


def allowed_categories(business: str) -> list[str]:
    return TAXONOMY.get(business, COMMON + [])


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


def classify_rules(business: str, message: str, subject: str | None = None) -> Classification:
    raw = f"{subject or ''} {message}"
    t = normalize(raw)
    extra: dict = {}
    negative = _has(t, COMPLAINT)
    sentiment = "negativo" if negative else ("positivo" if _has(t, r"(excelente|perfect\w*|felicit\w*|genial|encant\w*|muy buen\w*)") else "neutro")
    persons = _persons(t)
    day = re.search(rf"\b{DAY_CUE}\b", t)

    if negative:
        category, urgency = "reclamo", "alta"
        action = "Contactar al cliente hoy para resolver el reclamo y registrar lo ocurrido."
        summary = f"Reclamo: {_trim(message, 220)}"
    elif business == "hamburgueseria":
        if _has(t, r"(personas|evento|cotizacion|catering|cumple\w*|empresa|invitados)") and persons and persons >= 10:
            category = "pedido_evento"
            urgency = "alta" if day else "media"
            extra = {"personas": persons, **({"fecha": day.group(1)} if day else {})}
            when = f" {day.group(1)}" if day else ""
            summary = f"Evento{when}, {persons} personas, pide cotización de catering."
            action = f"Cotizar catering para {persons} personas y responder hoy."
        elif _has(t, r"(proveedor\w*|papas|suministro|distribuidor\w*)"):
            category, urgency = "proveedor", "baja"
            summary = f"Proveedor ofrece productos o servicios. {_trim(message, 200)}"
            action = "Guardar el contacto; revisar cuando se evalúen proveedores."
        elif _has(t, r"(trabajo|empleo|vacante\w*|curriculum|cv)"):
            category, urgency = "trabajo", "baja"
            summary = f"Consulta por trabajo. {_trim(message, 200)}"
            action = "Responder con el proceso de postulación."
        elif _has(t, r"(pedido|pedir|combo\w*|hamburguesa\w*|delivery|despacho)"):
            category, urgency = "pedido_normal", "media"
            summary = f"Pedido o consulta de pedido. {_trim(message, 200)}"
            action = "Confirmar el pedido con el cliente."
        elif _has(t, r"(horario\w*|direccion|donde|abren|menu|carta)"):
            category, urgency = "informacion", "baja"
            summary = f"Consulta de información. {_trim(message, 200)}"
            action = "Responder con horario, dirección o carta."
        else:
            category, urgency = "otro", "baja"
            summary = _trim(message, 250)
            action = "Revisar manualmente."
    else:  # clinica (y por defecto)
        if _has(t, URGENT_CLINIC) and _has(t, r"(cupo\w*|urgenci\w*|dolor)"):
            category, urgency = "agenda", "alta"
            summary = "Solicita cupo de urgencia el mismo día; derivar a recepción."
            action = "Derivar a recepción para revisar cupo de urgencia hoy."
        elif _has(t, r"(valor\w*|precio\w*|cuanto\w*|cuesta\w*|costo\w*)"):
            category, urgency = "precios", "baja"
            summary = f"Consulta de precios o cobertura. {_trim(message, 220)}"
            action = "Responder con valores referenciales y condiciones de previsión."
        elif _has(t, r"(hora|cita|cupo\w*|agendar|reservar|limpieza)"):
            category, urgency = "agenda", "media"
            summary = f"Solicita hora. {_trim(message, 220)}"
            action = "Escribir o llamar para ofrecer horas disponibles."
        elif "?" in raw or _has(t, r"(consulta\w*|informacion|ortodoncia|como|que)"):
            category, urgency = "informacion", "media"
            summary = f"Consulta de información. {_trim(message, 220)}"
            action = "Responder la consulta y ofrecer una evaluación."
        else:
            category, urgency = "otro", "baja"
            summary = _trim(message, 250)
            action = "Revisar manualmente."
        if category in {"agenda", "precios"}:
            m = re.search(r"\b(limpieza|blanqueamiento|ortodoncia|endodoncia|extraccion|implante\w*)\b", t)
            if m:
                extra["tratamiento"] = m.group(1)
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
    "No inventes datos que no estén en el mensaje. No des indicaciones médicas. Usa SOLO estas categorías: {cats}. "
    "El resumen tiene 2-3 líneas máximo y next_action es una acción concreta para el equipo."
)


def _llm_classify(business: str, message: str, subject: str | None) -> LLMResult:
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_openai import ChatOpenAI

    llm = ChatOpenAI(model=config.env("OPENAI_MODEL", "gpt-4o-mini"), api_key=config.env("OPENAI_API_KEY"),
                     temperature=0).with_structured_output(LLMResult)
    prompt = ChatPromptTemplate.from_messages([("system", SYSTEM), ("human", "Negocio: {biz}\nAsunto: {subject}\nMensaje:\n{message}")])
    return (prompt | llm).invoke({"cats": ", ".join(allowed_categories(business)), "biz": business,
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
