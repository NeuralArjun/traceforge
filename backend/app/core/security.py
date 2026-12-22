"""Password hashing, session tokens and at-rest encryption."""

import base64
import hashlib
import hmac
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

log = logging.getLogger(__name__)
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}
_KEYRING_SERVICE = "traceforge"


@lru_cache
def master_key() -> bytes:
    """TRACEFORGE_SECRET_KEY, else the OS credential store, else a private key file."""
    settings = get_settings()
    configured = settings.secret_key.get_secret_value()
    if configured:
        return configured.encode()
    if settings.use_keyring:
        try:
            import keyring

            stored = keyring.get_password(_KEYRING_SERVICE, "master-key")
            if not stored:
                stored = secrets.token_urlsafe(48)
                keyring.set_password(_KEYRING_SERVICE, "master-key", stored)
            return stored.encode()
        except Exception as exc:  # no credential store (containers, headless Linux)
            log.warning("OS credential store unavailable (%s); using key file", type(exc).__name__)
    path = settings.data_dir / "master.key"
    if not path.exists():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as handle:
            handle.write(secrets.token_urlsafe(48))
    return path.read_text().strip().encode()


def _derive(purpose: str) -> bytes:
    return hmac.new(master_key(), purpose.encode(), hashlib.sha256).digest()


def encrypt(text: str) -> str:
    return Fernet(base64.urlsafe_b64encode(_derive("storage"))).encrypt(text.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return Fernet(base64.urlsafe_b64encode(_derive("storage"))).decrypt(token.encode()).decode()
    except InvalidToken:
        log.error("Stored value cannot be decrypted; was the master key changed?")
        return ""


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
        candidate = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **_SCRYPT)
    except ValueError:
        return False
    return hmac.compare_digest(candidate.hex(), digest)


def create_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "iat": now, "exp": now + timedelta(hours=get_settings().session_hours)}
    return jwt.encode(payload, _derive("session"), algorithm="HS256")


def read_token(token: str) -> int | None:
    try:
        return int(jwt.decode(token, _derive("session"), algorithms=["HS256"])["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
