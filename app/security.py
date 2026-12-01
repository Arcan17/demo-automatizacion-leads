"""Seguridad ligera en memoria: rate limiting, bloqueo de login y sesiones de bandeja.

Estado por proceso (una instancia). Para varias instancias usar Redis u otro almacen compartido.
"""
from __future__ import annotations

import secrets
import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    """Ventana deslizante: `limit` eventos por `window` segundos por clave. limit<=0 desactiva."""

    def __init__(self, limit: int, window: float = 60.0):
        self.limit, self.window = limit, window
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str) -> bool:
        if self.limit <= 0:
            return True
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True


class LoginLimiter:
    """Bloquea una clave (IP) tras `max_fail` intentos fallidos dentro de `window` segundos."""

    def __init__(self, max_fail: int = 5, window: float = 300.0):
        self.max_fail, self.window = max_fail, window
        self._fails: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque:
        q = self._fails[key]
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._prune(key, time.monotonic())) >= self.max_fail

    def fail(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._prune(key, now).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)


class SessionStore:
    """Tokens de sesion aleatorios (no derivados de la contrasena), con expiracion."""

    def __init__(self, ttl: float = 8 * 3600):
        self.ttl = ttl
        self._tokens: dict[str, float] = {}
        self._lock = threading.Lock()

    def create(self) -> str:
        tok = secrets.token_urlsafe(32)
        with self._lock:
            now = time.monotonic()
            self._tokens = {t: exp for t, exp in self._tokens.items() if exp > now}
            self._tokens[tok] = now + self.ttl
        return tok

    def valid(self, token: str | None) -> bool:
        if not token:
            return False
        with self._lock:
            exp = self._tokens.get(token)
            return exp is not None and exp > time.monotonic()


def client_ip(request) -> str:
    return request.client.host if request.client else "unknown"


def is_https(request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "") == "https"
