"""Correcciones de la auditoría funcional del 2026-12-07 (hallazgos A1, A2 y A3)."""
import csv

H_BUENA = {"X-Dashboard-Password": "dash-pw"}
H_MALA = {"X-Dashboard-Password": "otra-cosa"}
FORMULA = '=HYPERLINK("http://ejemplo.invalid","clic")'


# A1 · Un texto del formulario público no debe llegar como fórmula a la planilla.
def test_csv_neutraliza_formulas(client, tmp_path):
    for nombre in (FORMULA, "+56 9 1234", "-resta", "@SUMA(A1)"):
        assert client.post("/api/leads", json={"name": nombre, "email": "x@example.com",
                                               "message": "=1+1 hola"}).status_code == 201
    filas = list(csv.DictReader(open(tmp_path / "exports" / "leads.csv", encoding="utf-8")))
    nombres = {f["name"] for f in filas}
    assert nombres == {"'" + FORMULA, "'+56 9 1234", "'-resta", "'@SUMA(A1)"}
    assert all(not f[c].startswith(("=", "+", "-", "@")) for f in filas for c in f)


def test_csv_no_toca_textos_normales(client, tmp_path):
    client.post("/api/leads", json={"name": "Zoe Díaz", "email": "z@example.com", "message": "hola"})
    fila = next(csv.DictReader(open(tmp_path / "exports" / "leads.csv", encoding="utf-8")))
    assert fila["name"] == "Zoe Díaz" and fila["email"] == "z@example.com"


# A2 · Sin contraseña y sin modo demo explícito, el panel queda cerrado.
def test_panel_cerrado_sin_clave_ni_modo_demo(seeded, monkeypatch):
    monkeypatch.delenv("DEMO_ABIERTA", raising=False)
    assert seeded.get("/").status_code == 503
    assert "DASHBOARD_PASSWORD" in seeded.get("/").text
    for metodo, ruta in [("get", "/api/stats"), ("post", "/api/export"), ("get", "/leads/L-S001"),
                         ("get", "/simulate-email"), ("post", "/api/simulate-email"), ("post", "/api/jobs/daily-report")]:
        assert getattr(seeded, metodo)(ruta).status_code == 503, ruta
    # Lo público sigue funcionando.
    assert seeded.get("/form").status_code == 200 and seeded.get("/health").status_code == 200
    assert seeded.post("/api/leads", json={"name": "A", "email": "a@example.com", "message": "hola"}).status_code == 201


def test_modo_demo_explicito_abre_el_panel(seeded, monkeypatch):
    monkeypatch.setenv("DEMO_ABIERTA", "1")
    assert seeded.get("/").status_code == 200 and seeded.get("/api/stats").status_code == 200


def test_cron_secret_sigue_funcionando_sin_clave_de_panel(seeded, monkeypatch):
    monkeypatch.delenv("DEMO_ABIERTA", raising=False)
    monkeypatch.setenv("CRON_SECRET", "k")
    assert seeded.post("/api/jobs/daily-report", headers={"X-Cron-Secret": "k"}).status_code == 200
    assert seeded.post("/api/jobs/daily-report", headers={"X-Cron-Secret": "x"}).status_code == 401


# A3 · Una contraseña incorrecta por cabecera nunca abre el panel.
def test_cabecera_con_clave_incorrecta_rechazada(seeded, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "dash-pw")
    assert seeded.get("/api/stats", headers=H_MALA).status_code == 401
    assert seeded.post("/api/export", headers=H_MALA).status_code == 401
    assert seeded.get("/", headers=H_MALA, follow_redirects=False).status_code == 303
    assert seeded.get("/api/stats", headers=H_BUENA).status_code == 200


def test_cabecera_incorrecta_cuenta_para_el_bloqueo(seeded, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "dash-pw")
    for _ in range(5):
        assert seeded.get("/api/stats", headers=H_MALA).status_code == 401
    assert seeded.get("/api/stats", headers=H_BUENA).status_code == 429


def test_cookie_inventada_no_abre_el_panel(seeded, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "dash-pw")
    seeded.cookies.set("dash_auth", "inventada")
    assert seeded.get("/api/stats").status_code == 401
