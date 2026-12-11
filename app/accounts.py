"""Passwords, signed login cookies and login throttling. Standard library only."""

import base64
import hashlib
import hmac
import os
import secrets
import time
from pathlib import Path

from app.models import User

COOKIE = "gst_session"
MIN_PASSWORD = 8
_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        candidate = hashlib.scrypt(password.encode(), salt=_unb64(salt), **_SCRYPT)
        return hmac.compare_digest(candidate, _unb64(digest))
    except (ValueError, TypeError):
        return False


_DUMMY_HASH = hash_password(secrets.token_hex(8))


def check_login(user: User | None, password: str) -> bool:
    """Always does one hash, so an unknown username takes as long as a wrong password."""
    if user is None or not user.is_active:
        verify_password(password, _DUMMY_HASH)
        return False
    return verify_password(password, user.password_hash)


def password_problem(password: str) -> str | None:
    if len(password) < MIN_PASSWORD:
        return f"The password must be at least {MIN_PASSWORD} characters."
    if password.lower() == password and password.isalpha():
        return "Add a digit or a capital letter to the password."
    return None


def load_secret(configured: str, folder: Path) -> bytes:
    """The signing key: from settings, else a random one saved beside the data."""
    if configured:
        return configured.encode()
    path = folder / "secret.key"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(32), encoding="ascii")
        try:
            path.chmod(0o600)
        except OSError:
            pass
    return path.read_text(encoding="ascii").strip().encode()


def _signature(secret: bytes, user: User, expires: int) -> str:
    # The password hash is part of the signed text, so changing the password signs everyone out.
    message = f"{user.id}.{expires}.{user.password_hash}".encode()
    return _b64(hmac.new(secret, message, hashlib.sha256).digest())


def make_token(secret: bytes, user: User, hours: int, now: float | None = None) -> str:
    expires = int((now or time.time()) + hours * 3600)
    return f"{user.id}.{expires}.{_signature(secret, user, expires)}"


def token_user_id(token: str | None) -> int | None:
    try:
        return int((token or "").split(".")[0])
    except ValueError:
        return None


def token_valid(secret: bytes, token: str | None, user: User, now: float | None = None) -> bool:
    try:
        uid, expires, signature = (token or "").split(".")
        expires_at = int(expires)
    except ValueError:
        return False
    if int(uid) != user.id or expires_at < (now or time.time()) or not user.is_active:
        return False
    return hmac.compare_digest(signature, _signature(secret, user, expires_at))


class LoginThrottle:
    """Refuses further attempts after too many failures for one address and username."""

    def __init__(self, attempts: int = 5, window: int = 300):
        self.attempts, self.window = attempts, window
        self._failures: dict[str, list[float]] = {}

    def _recent(self, key: str, now: float) -> list[float]:
        recent = [t for t in self._failures.get(key, []) if now - t < self.window]
        self._failures[key] = recent
        return recent

    def blocked(self, key: str, now: float | None = None) -> bool:
        return len(self._recent(key, now or time.time())) >= self.attempts

    def failed(self, key: str, now: float | None = None) -> None:
        now = now or time.time()
        self._recent(key, now).append(now)

    def succeeded(self, key: str) -> None:
        self._failures.pop(key, None)
