"""
Seguridad: hash de contraseñas (PBKDF2, stdlib) y tokens JWT (HS256, stdlib).
Sin dependencias externas para minimizar la superficie de instalación.
"""
import os
import hmac
import json
import time
import base64
import hashlib
import secrets

# Clave secreta del servidor: se persiste junto a la DB para sobrevivir reinicios
from database.connection import DB_DIR

_SECRET_FILE = os.path.join(DB_DIR, ".secret_key")


def _get_secret() -> bytes:
    env = os.environ.get("ALIMENTOS_WEB_SECRET")
    if env:
        return env.encode()
    if os.path.exists(_SECRET_FILE):
        with open(_SECRET_FILE, "rb") as f:
            return f.read()
    key = secrets.token_bytes(32)
    with open(_SECRET_FILE, "wb") as f:
        f.write(key)
    return key


SECRET = _get_secret()
TOKEN_TTL = 12 * 3600  # 12 horas de sesión


# ── Contraseñas ──────────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000)
    return f"pbkdf2${salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, hex_dk = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000)
        return hmac.compare_digest(dk.hex(), hex_dk)
    except Exception:
        return False


# ── JWT (HS256) ──────────────────────────────────────────────────────────────

def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def create_token(username: str, rol: str) -> str:
    header  = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64(json.dumps({
        "sub": username, "rol": rol, "exp": int(time.time()) + TOKEN_TTL,
    }).encode())
    signing_input = f"{header}.{payload}".encode()
    sig = _b64(hmac.new(SECRET, signing_input, hashlib.sha256).digest())
    return f"{header}.{payload}.{sig}"


def decode_token(token: str):
    """Devuelve el payload si el token es válido y no expiró; si no, None."""
    try:
        header, payload, sig = token.split(".")
        signing_input = f"{header}.{payload}".encode()
        expected = _b64(hmac.new(SECRET, signing_input, hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        data = json.loads(_unb64(payload))
        if data.get("exp", 0) < time.time():
            return None
        return data
    except Exception:
        return None
