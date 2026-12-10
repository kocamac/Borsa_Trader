"""Oturum, CSRF ve hız sınırı. Parola ve belirteçler günlüğe yazılmaz."""

from __future__ import annotations

import hmac
import secrets
import threading
import time

SESSION_SECONDS = 12 * 3600
LOGIN_WINDOW = 300
LOGIN_MAX_FAILS = 5


class Sessions:
    def __init__(self, password: str):
        self.password = password
        self._data: dict[str, dict] = {}
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def new(self, authed: bool) -> tuple[str, dict]:
        sid = secrets.token_urlsafe(32)
        sess = {"csrf": secrets.token_urlsafe(24), "authed": authed, "at": time.time()}
        with self._lock:
            self._data[sid] = sess
            if len(self._data) > 500:                       # tek kullanıcılı araç; eskileri at
                for k in sorted(self._data, key=lambda x: self._data[x]["at"])[:100]:
                    self._data.pop(k, None)
        return sid, sess

    def get(self, sid: str | None) -> dict | None:
        if not sid:
            return None
        with self._lock:
            sess = self._data.get(sid)
            if sess and time.time() - sess["at"] > SESSION_SECONDS:
                self._data.pop(sid, None)
                return None
            return sess

    def drop(self, sid: str | None) -> None:
        with self._lock:
            self._data.pop(sid or "", None)

    def check_password(self, candidate: str) -> bool:
        return bool(self.password) and hmac.compare_digest(candidate.encode(), self.password.encode())

    def throttled(self, ip: str) -> int:
        """Sınırdaysa kalan saniye, değilse 0."""
        now = time.time()
        with self._lock:
            hits = [t for t in self._fails.get(ip, []) if now - t < LOGIN_WINDOW]
            self._fails[ip] = hits
            return int(LOGIN_WINDOW - (now - hits[0])) + 1 if len(hits) >= LOGIN_MAX_FAILS else 0

    def failed(self, ip: str) -> None:
        with self._lock:
            self._fails.setdefault(ip, []).append(time.time())

    def reset(self, ip: str) -> None:
        with self._lock:
            self._fails.pop(ip, None)


def csrf_ok(sess: dict | None, token: str | None) -> bool:
    return bool(sess and token and hmac.compare_digest(sess["csrf"], token))
