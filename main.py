"""
Sistema de Gestión — Área de Alimentos — Comuna de Fighiera
Plataforma Web (FastAPI). Punto de entrada.

Ejecutar:  uvicorn main:app --host 0.0.0.0 --port 8000
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastapi import FastAPI, Request, Depends
from fastapi.responses import RedirectResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.exceptions import HTTPException as FastAPIHTTPException

from database.connection import init_db, SessionLocal
from database.models import Usuario
from utils.security import hash_password
from utils.deps import get_current_user

from routers import auth, establecimientos, inscriptos, deudas, rubros_emision
from routers import inspecciones, dashboard, reportes, public

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = FastAPI(title="Área de Alimentos — Comuna de Fighiera",
              docs_url="/api/docs", redoc_url=None)

app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

# Versión de assets: cambia con cada reinicio del servidor para invalidar la caché
# del navegador (evita que se quede con un app.js viejo).
import time as _time
templates.env.globals["ASSET_VER"] = int(_time.time())

# Routers de la API
app.include_router(auth.router)
app.include_router(establecimientos.router)
app.include_router(inscriptos.router)
app.include_router(deudas.router)
app.include_router(rubros_emision.router)
app.include_router(inspecciones.router)
app.include_router(dashboard.router)
app.include_router(reportes.router)
app.include_router(public.router)
app.include_router(public.admin)


# Cada cuánto se revisa si hay que emitir un período (segundos). 12 h.
INTERVALO_EMISION = int(os.environ.get("ALIMENTOS_INTERVALO_EMISION", 12 * 3600))
# Access emite mediante una acción explícita. El automatismo queda disponible
# como opción de despliegue, pero desactivado por defecto para no crear períodos
# futuros sin confirmación del operador.
EMISION_AUTO = os.environ.get("ALIMENTOS_EMISION_AUTO", "0") == "1"


def _correr_emision_automatica():
    """Crea los períodos del año en curso que falten y emite sus boletas.
    Idempotente: si ya está todo emitido, no hace nada."""
    from utils.emision_auto import ejecutar_automatico
    db = SessionLocal()
    try:
        r = ejecutar_automatico(db)
        if r["periodos_creados"]:
            print(f">> Períodos de emisión creados: {', '.join(r['periodos_creados'])}")
        if r["creadas"]:
            detalle = ", ".join(f"{d['periodo']}: {d['creadas']}" for d in r["detalle"]
                                if d["creadas"])
            print(f">> Emisión automática — {r['creadas']} boleta(s) generada(s) ({detalle})")
    finally:
        db.close()


async def _bucle_emision_automatica():
    """Chequeo periódico, para que el período 2 se emita aunque el servidor
    lleve meses encendido sin reiniciarse."""
    import asyncio
    from starlette.concurrency import run_in_threadpool
    while True:
        try:
            await run_in_threadpool(_correr_emision_automatica)
        except Exception as e:                      # nunca tumbar el servidor por esto
            print(f"!! Emisión automática falló: {e}")
        await asyncio.sleep(INTERVALO_EMISION)


@app.on_event("startup")
async def startup():
    init_db()
    # Usuario administrador inicial si la tabla está vacía
    db = SessionLocal()
    try:
        from utils.tasas import asegurar_configuracion_mora
        asegurar_configuracion_mora(db)
        if db.query(Usuario).count() == 0:
            db.add(Usuario(
                username="admin",
                password_hash=hash_password(os.environ.get("ALIMENTOS_ADMIN_PASS", "admin123")),
                nombre="Administrador",
                rol="admin",
            ))
            db.commit()
            print(">> Usuario inicial creado: admin / admin123 (cambiar en producción)")
    finally:
        db.close()

    if EMISION_AUTO:
        import asyncio
        asyncio.create_task(_bucle_emision_automatica())
    else:
        print(">> Emisión automática DESACTIVADA (ALIMENTOS_EMISION_AUTO=0)")


@app.exception_handler(FastAPIHTTPException)
async def auth_redirect_handler(request: Request, exc: FastAPIHTTPException):
    """Si una página HTML recibe 401, redirigir al login en vez de mostrar JSON."""
    if exc.status_code == 401 and not request.url.path.startswith("/api"):
        return RedirectResponse(f"/login?next={request.url.path}", status_code=303)
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


# ── Páginas ──────────────────────────────────────────────────────────────────

def _page(request: Request, template: str, user: dict, **ctx):
    return templates.TemplateResponse(request, template, {"user": user, **ctx})


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, error: int = 0):
    return templates.TemplateResponse(request, "login.html", {"error": error})


@app.get("/", response_class=HTMLResponse)
def home(request: Request, user: dict = Depends(get_current_user)):
    return _page(request, "admin_dashboard.html", user, active="dashboard")


@app.get("/establecimientos", response_class=HTMLResponse)
def page_estab(request: Request, user: dict = Depends(get_current_user)):
    return _page(request, "establecimientos.html", user, active="establecimientos")


@app.get("/inscriptos", response_class=HTMLResponse)
def page_inscriptos(request: Request, user: dict = Depends(get_current_user)):
    return _page(request, "inscriptos.html", user, active="inscriptos")


@app.get("/deudas", response_class=HTMLResponse)
def page_deudas(request: Request, user: dict = Depends(get_current_user)):
    return _page(request, "deudas.html", user, active="deudas")


@app.get("/auditorias", response_class=HTMLResponse)
def page_auditorias(request: Request, user: dict = Depends(get_current_user)):
    return _page(request, "auditorias.html", user, active="auditorias")


@app.get("/sanidad", response_class=HTMLResponse)
def page_sanidad(request: Request, user: dict = Depends(get_current_user)):
    return _page(request, "sanidad.html", user, active="sanidad")


@app.get("/rubros", response_class=HTMLResponse)
def page_rubros(request: Request, user: dict = Depends(get_current_user)):
    return _page(request, "rubros_emision.html", user, active="rubros")


@app.get("/reportes", response_class=HTMLResponse)
def page_reportes(request: Request, user: dict = Depends(get_current_user)):
    return _page(request, "reportes.html", user, active="reportes")


@app.get("/documentos", response_class=HTMLResponse)
def page_documentos(request: Request, user: dict = Depends(get_current_user)):
    return _page(request, "documentos.html", user, active="documentos")


# Rutas públicas (sin autenticación)

@app.get("/informacion", response_class=HTMLResponse)
@app.get("/usuario", response_class=HTMLResponse)
@app.get("/guia", response_class=HTMLResponse)
def public_info(request: Request):
    return templates.TemplateResponse(request, "public_info.html")


@app.get("/consulta", response_class=HTMLResponse)
def public_search(request: Request):
    return templates.TemplateResponse(request, "public_search.html")


@app.get("/portal", response_class=HTMLResponse)
def merchant_portal(request: Request):
    return templates.TemplateResponse(request, "merchant_portal.html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
