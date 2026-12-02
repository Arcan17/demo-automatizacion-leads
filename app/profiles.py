"""Perfiles de negocio: un cliente nuevo = un archivo JSON en data/businesses/ (sin tocar el codigo)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import config

_cache: dict[str, dict] | None = None
_cache_dir: Path | None = None
ID_RE = re.compile(r"^[a-z0-9_]{1,40}$")
COMMON_CATEGORIES = ["informacion", "reclamo", "otro"]


def profiles_dir() -> Path:
    raw = config.env("BUSINESSES_DIR")
    return Path(raw) if raw else config.BASE_DIR / "data" / "businesses"


def reset() -> None:
    global _cache
    _cache = None


def _validate(pid: str, p: dict) -> dict:
    if not ID_RE.match(pid):
        raise ValueError(f"id de negocio inválido: {pid!r} (usa a-z, 0-9 y _)")
    if not p.get("name"):
        raise ValueError(f"{pid}: falta 'name'")
    p.setdefault("categories", COMMON_CATEGORIES)
    for k in ("rules", "detect"):
        p.setdefault(k, [])
    p.setdefault("fallback", {"category": "otro", "urgency": "baja", "summary": "{msg}", "trim": 250,
                              "action": "Revisar manualmente."})
    p.setdefault("extract", {})
    p.setdefault("form_intro", "Cuéntanos qué necesitas y te responderemos.")
    p.setdefault("nav_label", f"Formulario {p['name']}")
    for r in p["rules"] + [p["fallback"]]:
        if r.get("category") not in p["categories"]:
            raise ValueError(f"{pid}: categoría {r.get('category')!r} fuera de 'categories'")
        for rx in r.get("all", []):
            re.compile(rx)
    return p


def load_all() -> dict[str, dict]:
    global _cache, _cache_dir
    d = profiles_dir()
    if _cache is None or _cache_dir != d:
        out: dict[str, dict] = {}
        for f in sorted(d.glob("*.json")):
            if f.stem.startswith("_"):
                continue
            out[f.stem] = _validate(f.stem, json.loads(f.read_text(encoding="utf-8")))
        if not out:
            raise RuntimeError(f"No hay perfiles de negocio en {d}")
        _cache, _cache_dir = out, d
    return _cache


def get(business: str) -> dict | None:
    return load_all().get(business)


def names() -> dict[str, str]:
    return {k: v["name"] for k, v in load_all().items()}


def default_id() -> str:
    allp = load_all()
    for k, v in allp.items():
        if v.get("default"):
            return k
    return next(iter(allp))


def allowed_categories(business: str) -> list[str]:
    p = get(business)
    return list(p["categories"]) if p else list(COMMON_CATEGORIES)


def guess(text: str) -> str:
    t = text.lower()
    for k, v in load_all().items():
        if any(w in t for w in v["detect"]):
            return k
    return default_id()
