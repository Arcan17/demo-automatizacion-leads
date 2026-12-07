from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=False)

STATUSES = ["nuevo", "en_revision", "contactado", "descartado"]
FICTION_BANNER = ("DATOS FICTICIOS. Estas empresas no existen. Los leads, correos y cifras son "
                  "material de demostración.")


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def flag(name: str, default: str = "0") -> bool:
    return env(name, default).lower() in {"1", "true", "si", "yes"}


def database_url() -> str:
    url = env("DATABASE_URL")
    if not url:
        return f"sqlite:///{BASE_DIR / 'data' / 'app.db'}"
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def timezone() -> str:
    return env("TIMEZONE", "America/Santiago")


def exports_dir() -> Path:
    raw = env("EXPORT_DIR")
    return Path(raw) if raw else BASE_DIR / "data" / "exports"


def int_env(name: str, default: int) -> int:
    try:
        return int(env(name, str(default)))
    except ValueError:
        return default


def demo_abierta() -> bool:
    """Panel sin contraseña SOLO si se pide explícitamente (demo con datos ficticios).

    Sin DASHBOARD_PASSWORD y sin DEMO_ABIERTA=1 el panel queda cerrado (falla cerrado):
    olvidar la variable en un despliegue con datos reales no debe dejarlos expuestos.
    """
    return flag("DEMO_ABIERTA")
