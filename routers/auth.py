"""Login y gestión de accesos (JWT en cookie HttpOnly)."""
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import Usuario
from utils.security import verify_password, create_token, TOKEN_TTL

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
def login(request: Request,
          username: str = Form(...),
          password: str = Form(...),
          db: Session = Depends(get_db)):
    user = db.query(Usuario).filter(
        Usuario.username == username.strip().lower(),
        Usuario.activo == True,
    ).first()
    if not user or not verify_password(password, user.password_hash):
        return RedirectResponse("/login?error=1", status_code=303)

    token = create_token(user.username, user.rol or "operador")
    resp = RedirectResponse("/", status_code=303)
    resp.set_cookie("session", token, max_age=TOKEN_TTL,
                    httponly=True, samesite="lax")
    return resp


@router.get("/logout")
def logout():
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie("session")
    return resp
