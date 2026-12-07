"""Correcciones de los hallazgos de severidad baja de la auditoría del 2026-12-07 (B1–B7)."""
import json
import re
from pathlib import Path

from sqlalchemy import select

from app import db
from app.models import Lead

RAIZ = Path(__file__).resolve().parent.parent
CAMILA = {"from": "Camila Rojas <camila.rojas@example.com>", "subject": "Cotización cumple 40 personas viernes",
          "business": "hamburgueseria",
          "text": "Hola, quiero cotizar mini burgers para 40 personas este viernes. ¿Pueden confirmarme hoy?"}


def _crear(client, cuerpo=CAMILA):
    r = client.post("/api/simulate-email", json=cuerpo)
    assert r.status_code == 201, r.text
    return r.json()["public_id"]


# B1 · Un lead urgente descartado no aparece como urgente en el reporte.
def test_descartado_no_cuenta_como_urgente(seeded):
    assert seeded.post("/leads/L-S007/status", json={"status": "descartado"}).status_code == 200
    j = seeded.post("/api/jobs/daily-report").json()
    urgentes = j["body_markdown"].split("## Urgentes")[1].split("##")[0]
    assert "L-S007" not in urgentes
    assert "L-S006" in urgentes  # otro urgente (Felipe Araya) sí sigue


# B2 · La misma persona escribiendo dos veces por el mismo tema queda marcada y no se cuenta doble.
def test_consulta_repetida_marcada_como_posible_duplicado(client):
    primero = _crear(client)
    segundo = _crear(client, {**CAMILA, "text": CAMILA["text"] + " Gracias de nuevo."})
    with db.session_scope() as s:
        lead = s.scalar(select(Lead).where(Lead.public_id == segundo))
        assert (lead.extra or {}).get("posible_duplicado_de") == primero
        assert "posible_duplicado_de" not in (s.scalar(select(Lead).where(Lead.public_id == primero)).extra or {})
    j = client.post("/api/jobs/daily-report").json()
    assert j["urgent_count"] == 1
    assert f"{segundo} repite a {primero}" in j["body_markdown"]
    assert f"posible duplicado de {primero}" in client.get("/").text


def test_otra_persona_u_otro_tema_no_es_duplicado(client):
    _crear(client)
    otra = _crear(client, {**CAMILA, "from": "Otra Persona <otra@example.com>"})
    reclamo = _crear(client, {**CAMILA, "subject": "Reclamo", "text": "El pedido llegó frío y faltó una bebida."})
    with db.session_scope() as s:
        for pid in (otra, reclamo):
            assert "posible_duplicado_de" not in (s.scalar(select(Lead).where(Lead.public_id == pid)).extra or {})


def test_correo_distinto_en_mayusculas_es_la_misma_persona(client):
    primero = _crear(client)
    segundo = _crear(client, {**CAMILA, "from": "Camila Rojas <CAMILA.ROJAS@EXAMPLE.COM>"})
    with db.session_scope() as s:
        assert s.scalar(select(Lead).where(Lead.public_id == segundo)).extra.get("posible_duplicado_de") == primero


# B3 · Todos los controles del panel y del detalle tienen nombre accesible.
def _controles_sin_nombre(html: str) -> list[str]:
    sin = []
    for m in re.finditer(r"<(input|select|textarea)\b([^>]*)>", html):
        attrs = m.group(2)
        if 'type="hidden"' in attrs:
            continue
        if "aria-label=" not in attrs:
            sin.append(attrs.strip()[:40])
    return sin


def test_filtros_y_estado_con_etiqueta(seeded):
    assert _controles_sin_nombre(seeded.get("/").text) == []
    detalle = seeded.get("/leads/L-S001").text
    assert 'aria-label="Estado del lead"' in detalle


# B4 · El reporte no revela rutas del servidor.
def test_reporte_no_muestra_ruta_absoluta(seeded, tmp_path):
    j = seeded.post("/api/jobs/daily-report").json()
    assert re.fullmatch(r"reportes/\d{4}-\d{2}-\d{2}\.md", j["artifact_path"])
    assert str(tmp_path) not in json.dumps(j)


# B5 · Panel y reporte nombran su ventana de tiempo.
def test_ventanas_de_tiempo_rotuladas(seeded):
    assert "Hoy (desde 00:00)" in seeded.get("/").text
    assert "**Leads en las últimas 24 h:**" in seeded.post("/api/jobs/daily-report").json()["body_markdown"]


# B6 · Los datos detectados se muestran como texto legible.
def test_datos_detectados_legibles(seeded):
    html = seeded.get("/leads/L-S007").text
    assert "40 personas" in html and "fecha: viernes" in html
    assert "{&#39;personas&#39;" not in html and "{'personas'" not in html


# B7 · Ejemplos con dominios reservados para documentación e ícono de pestaña.
def test_semillas_usan_dominios_de_ejemplo():
    textos = [(RAIZ / "data" / "seeds" / "leads.json").read_text(encoding="utf-8")]
    textos += [p.read_text(encoding="utf-8") for p in (RAIZ / "data" / "seeds" / "emails").glob("*.txt")]
    textos.append((RAIZ / "templates" / "simulate_email.html").read_text(encoding="utf-8"))
    for correo in re.findall(r"[\w.+-]+@([\w.-]+)", "\n".join(textos)):
        assert correo == "example.com" or correo.endswith(".example"), correo


def test_icono_de_pestana(client):
    html = client.get("/form").text
    assert 'rel="icon"' in html
    href = re.search(r'rel="icon" href="([^"]+)"', html).group(1)
    assert client.get(href).status_code == 200


def test_simulador_no_usa_innerhtml():
    assert "innerHTML" not in (RAIZ / "static" / "simulate.js").read_text(encoding="utf-8")


def test_tarjeta_urgentes_nuevos_no_cuenta_duplicados(seeded):
    antes = seeded.get("/api/stats").json()["urgent_new"]
    pid = _crear(seeded, {**CAMILA, "from": "Camila Rojas <camila.rojas@example.com>"})  # repite a L-S007
    with db.session_scope() as s:
        assert s.scalar(select(Lead).where(Lead.public_id == pid)).extra["posible_duplicado_de"] == "L-S007"
    assert seeded.get("/api/stats").json()["urgent_new"] == antes
    otro = _crear(seeded, {**CAMILA, "from": "Otra Persona <otra@example.com>"})  # urgente nuevo de verdad
    assert otro and seeded.get("/api/stats").json()["urgent_new"] == antes + 1
