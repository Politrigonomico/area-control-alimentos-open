"""Dependencias FastAPI compartidas (autenticación)."""
from fastapi import Request, HTTPException, status

from utils.security import decode_token


def get_current_user(request: Request) -> dict:
    """Lee el JWT de la cookie de sesión. Lanza 401 si no hay sesión válida.

    Para rutas de página (HTML) el manejador de excepciones de main.py
    redirige el 401 a /login.
    """
    token = request.cookies.get("session")
    data = decode_token(token) if token else None
    if not data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesión expirada o inexistente",
        )
    return data
