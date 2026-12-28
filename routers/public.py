"""Rutas públicas: buscador ciudadano y portal del comerciante (subida de PDFs)."""
import os
import re
from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile, File
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from database.connection import get_db, DB_DIR
from database.models import Establecimiento, Documento, Inscripto
from utils.deps import get_current_user
from utils.helpers import format_date

router = APIRouter(prefix="/api/public", tags=["public"])

UPLOAD_DIR = os.path.join(DB_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

MAX_PDF_MB = 10


@router.get("/buscar")
def buscar(q: str = "", db: Session = Depends(get_db)):
    """Buscador para el ciudadano: muestra solo datos públicos de
    establecimientos activos (sin montos ni deudas)."""
    if len(q.strip()) < 3:
        return []
    b = q.strip()
    rows = (db.query(Establecimiento)
            .filter(Establecimiento.baja == False)
            .filter(
                Establecimiento.nombre_establecimiento.ilike(f"%{b}%") |
                Establecimiento.codigo_establecimiento.ilike(f"%{b}%") |
                Establecimiento.domicilio_establecimiento.ilike(f"%{b}%"))
            .order_by(Establecimiento.nombre_establecimiento)
            .limit(30).all())
    return [{
        "codigo": e.codigo_establecimiento,
        "nombre": (e.nombre_establecimiento or "").title(),
        "domicilio": f"{e.domicilio_establecimiento or ''} {e.numero_establecimiento or ''}".strip().title(),
        "localidad": (e.localidad_establecimiento or "Fighiera").title(),
        "rubro": e.rubro_rel.nombre if e.rubro_rel else "—",
        "habilitado": (e.estado_tramite or "").upper() == "FINALIZADO",
        "estado": e.estado_tramite or "SIN DATOS",
        "fecha_certificado": format_date(e.fecha_certificado),
    } for e in rows]


@router.post("/documentacion/subir")
async def subir_documento(codigo_establecimiento: str = Form(...),
                          cuit: str = Form(...),
                          descripcion: str = Form(""),
                          archivo: UploadFile = File(...),
                          website: str = Form(""),
                          db: Session = Depends(get_db)):
    """El comerciante sube un PDF. Se valida que el CUIT coincida con el
    titular del establecimiento para evitar subidas de terceros."""
    # Honeypot anti-bots: 'website' es un campo señuelo oculto en el formulario.
    # Un humano nunca lo completa; si viene con datos, es un bot. Devolvemos un
    # "éxito" falso (sin guardar nada ni tocar la base) para que no reintente.
    if website.strip():
        return {"ok": True, "mensaje": "Documento recibido. Será revisado por el área."}

    e = db.query(Establecimiento).get(codigo_establecimiento.strip().upper())
    if not e:
        raise HTTPException(404, "Establecimiento no encontrado")

    cuit_limpio = re.sub(r"\D", "", cuit)
    titular: Inscripto | None = e.inscripto
    cuit_titular = re.sub(r"\D", "", (titular.numero_identificacion or "")) if titular else ""
    dni_titular = re.sub(r"\D", "", (titular.numero_documento or "")) if titular else ""
    if not cuit_limpio or cuit_limpio not in (cuit_titular, dni_titular):
        raise HTTPException(403, "El CUIT/DNI no coincide con el titular registrado")

    if not (archivo.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "Solo se aceptan archivos PDF")
    contenido = await archivo.read()
    if len(contenido) > MAX_PDF_MB * 1024 * 1024:
        raise HTTPException(400, f"El archivo supera los {MAX_PDF_MB} MB")
    if not contenido.startswith(b"%PDF"):
        raise HTTPException(400, "El archivo no es un PDF válido")

    nombre_seguro = re.sub(r"[^\w.\-]", "_", archivo.filename)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    ruta = os.path.join(UPLOAD_DIR, f"{e.codigo_establecimiento}_{ts}_{nombre_seguro}")
    with open(ruta, "wb") as f:
        f.write(contenido)

    doc = Documento(
        codigo_establecimiento=e.codigo_establecimiento,
        nombre_archivo=archivo.filename,
        ruta_archivo=ruta,
        descripcion=descripcion.strip()[:255],
    )
    db.add(doc)
    db.commit()
    return {"ok": True, "id": doc.id,
            "mensaje": "Documento recibido. Será revisado por el área."}


# ── Gestión de documentos subidos (solo personal autenticado) ────────────────

admin = APIRouter(prefix="/api/documentos", tags=["documentos"],
                  dependencies=[Depends(get_current_user)])


@admin.get("")
def listar_documentos(pendientes: bool = False, db: Session = Depends(get_db)):
    q = db.query(Documento)
    if pendientes:
        q = q.filter(Documento.revisado == False)
    rows = q.order_by(Documento.fecha_subida.desc()).all()
    return [{
        "id": d.id,
        "codigo": d.codigo_establecimiento,
        "establecimiento": (d.establecimiento.nombre_establecimiento or "").title()
                           if d.establecimiento else "",
        "archivo": d.nombre_archivo,
        "descripcion": d.descripcion or "",
        "fecha": d.fecha_subida.strftime("%d/%m/%Y %H:%M") if d.fecha_subida else "",
        "revisado": bool(d.revisado),
    } for d in rows]


@admin.get("/{doc_id}/descargar")
def descargar(doc_id: int, db: Session = Depends(get_db)):
    d = db.query(Documento).get(doc_id)
    if not d or not os.path.exists(d.ruta_archivo):
        raise HTTPException(404, "Documento no encontrado")
    return FileResponse(d.ruta_archivo, media_type="application/pdf",
                        filename=d.nombre_archivo)


@admin.post("/{doc_id}/revisar")
def marcar_revisado(doc_id: int, db: Session = Depends(get_db)):
    d = db.query(Documento).get(doc_id)
    if not d:
        raise HTTPException(404, "Documento no encontrado")
    d.revisado = True
    db.commit()
    return {"ok": True}


@admin.delete("/{doc_id}")
def eliminar_doc(doc_id: int, db: Session = Depends(get_db)):
    d = db.query(Documento).get(doc_id)
    if not d:
        raise HTTPException(404, "Documento no encontrado")
    try:
        if d.ruta_archivo and os.path.exists(d.ruta_archivo):
            os.remove(d.ruta_archivo)
    except OSError:
        pass
    db.delete(d)
    db.commit()
    return {"ok": True}
