"""Auditorías (inspecciones) y Sanidad — espejo de ui/sanidad_auditorias.py."""
import io
import os
import re
import zipfile
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from database.connection import get_db, DB_DIR
from database.models import Auditoria, Sanidad, Establecimiento
from utils.deps import get_current_user
from utils.helpers import parse_date_str, format_date, iso_date

router = APIRouter(prefix="/api", tags=["inspecciones"],
                   dependencies=[Depends(get_current_user)])

# Carpeta donde se guarda el material adjunto (un .zip por auditoría)
MATERIAL_DIR = os.path.join(DB_DIR, "material_auditorias")
os.makedirs(MATERIAL_DIR, exist_ok=True)

IMG_EXT = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}
MAX_MB_ARCHIVO = 25


def _zip_path(aid: int) -> str:
    return os.path.join(MATERIAL_DIR, f"aud_{aid}.zip")


def _comprimir_imagen(data: bytes, filename: str):
    """Reduce el peso de una imagen (máx 1600px, JPEG calidad 70).
    Si no es imagen o falla, devuelve los bytes originales."""
    ext = os.path.splitext(filename)[1].lower()
    if ext not in IMG_EXT:
        return data, filename
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(data))
        if img.mode in ("RGBA", "P", "LA"):
            img = img.convert("RGB")
        max_lado = 1600
        if max(img.size) > max_lado:
            ratio = max_lado / max(img.size)
            img = img.resize((int(img.width * ratio), int(img.height * ratio)))
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=70, optimize=True)
        return out.getvalue(), os.path.splitext(filename)[0] + ".jpg"
    except Exception:
        return data, filename


def _leer_zip(aid: int) -> dict:
    zp = _zip_path(aid)
    contenido = {}
    if os.path.exists(zp):
        with zipfile.ZipFile(zp) as z:
            for n in z.namelist():
                contenido[n] = z.read(n)
    return contenido


def _escribir_zip(aid: int, contenido: dict):
    zp = _zip_path(aid)
    if not contenido:
        if os.path.exists(zp):
            os.remove(zp)
        return
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in contenido.items():
            z.writestr(n, d)


def _listar_material(aid: int) -> list:
    zp = _zip_path(aid)
    if not os.path.exists(zp):
        return []
    out = []
    with zipfile.ZipFile(zp) as z:
        for info in z.infolist():
            out.append({"nombre": info.filename,
                        "tamano_kb": round(info.file_size / 1024, 1)})
    return out


# ── Auditorías ───────────────────────────────────────────────────────────────

@router.get("/auditorias")
def listar_auditorias(q: str = "", db: Session = Depends(get_db)):
    query = db.query(Auditoria)
    if q.strip():
        b = q.strip()
        query = query.filter(
            Auditoria.codigo_establecimiento.ilike(f"%{b}%") |
            Auditoria.alcances.ilike(f"%{b}%"))
    rows = query.order_by(Auditoria.fecha_auditoria.desc()).all()
    return [{
        "id": a.codigo_auditoria,
        "numero": int(a.numero_auditoria) if a.numero_auditoria else None,
        "codigo_establecimiento": a.codigo_establecimiento or "",
        "establecimiento": (a.establecimiento.nombre_establecimiento or "").title()
                           if a.establecimiento else (a.codigo_establecimiento or ""),
        "fecha": format_date(a.fecha_auditoria),
        "alcances": a.alcances or "",
        "conformidades": a.conformidades or "",
        "no_conformidades": a.no_conformidades or "",
    } for a in rows]


@router.get("/auditorias/proximo-numero")
def proximo_numero(db: Session = Depends(get_db)):
    ultimo = db.query(func.max(Auditoria.numero_auditoria)).scalar()
    return {"numero": int(ultimo or 0) + 1}


@router.get("/auditorias/{aid}")
def detalle_auditoria(aid: int, db: Session = Depends(get_db)):
    a = db.query(Auditoria).get(aid)
    if not a:
        raise HTTPException(404, "Auditoría no encontrada")
    return {
        "id": a.codigo_auditoria,
        "codigo_establecimiento": a.codigo_establecimiento or "",
        "numero": int(a.numero_auditoria) if a.numero_auditoria else None,
        "fecha": iso_date(a.fecha_auditoria),
        "alcances": a.alcances or "",
        "conformidades": a.conformidades or "",
        "no_conformidades": a.no_conformidades or "",
        "conclusiones": a.conclusiones or "",
        "acta_multinfuncion": a.acta_multinfuncion or "",
        "material_adjunto": a.material_adjunto or "",
    }


class AuditoriaIn(BaseModel):
    codigo_establecimiento: str = ""
    numero: float | None = None
    fecha: str = ""
    alcances: str = ""
    conformidades: str = ""
    no_conformidades: str = ""
    conclusiones: str = ""
    acta_multinfuncion: str = ""
    material_adjunto: str = ""


def _aplicar_aud(a: Auditoria, data: AuditoriaIn):
    a.codigo_establecimiento = data.codigo_establecimiento or None
    a.numero_auditoria = data.numero
    a.fecha_auditoria = parse_date_str(data.fecha)
    a.alcances = data.alcances
    a.conformidades = data.conformidades
    a.no_conformidades = data.no_conformidades
    a.conclusiones = data.conclusiones
    a.acta_multinfuncion = data.acta_multinfuncion
    a.material_adjunto = data.material_adjunto


@router.post("/auditorias")
def crear_auditoria(data: AuditoriaIn, db: Session = Depends(get_db)):
    a = Auditoria()
    if data.numero is None:
        ultimo = db.query(func.max(Auditoria.numero_auditoria)).scalar()
        data.numero = float(int(ultimo or 0) + 1)
    _aplicar_aud(a, data)
    db.add(a)
    db.commit()
    return {"ok": True, "id": a.codigo_auditoria}


@router.put("/auditorias/{aid}")
def actualizar_auditoria(aid: int, data: AuditoriaIn, db: Session = Depends(get_db)):
    a = db.query(Auditoria).get(aid)
    if not a:
        raise HTTPException(404, "Auditoría no encontrada")
    _aplicar_aud(a, data)
    db.commit()
    return {"ok": True}


@router.delete("/auditorias/{aid}")
def eliminar_auditoria(aid: int, db: Session = Depends(get_db)):
    a = db.query(Auditoria).get(aid)
    if not a:
        raise HTTPException(404, "Auditoría no encontrada")
    db.delete(a)
    db.commit()
    # Borrar también el material adjunto asociado
    zp = _zip_path(aid)
    if os.path.exists(zp):
        try:
            os.remove(zp)
        except OSError:
            pass
    return {"ok": True}


@router.get("/auditorias/{aid}/acta.pdf")
def acta_pdf(aid: int, db: Session = Depends(get_db)):
    from utils.pdf_generator import doc_acta_auditoria, _auto_path
    path = _auto_path(f"acta_auditoria_{aid}.pdf")
    doc_acta_auditoria(db, path, aid)
    return FileResponse(path, media_type="application/pdf",
                        filename=os.path.basename(path),
                        content_disposition_type="inline")


# ── Material adjunto (fotos comprimidas en un .zip por auditoría) ─────────────

@router.get("/auditorias/{aid}/material")
def listar_material(aid: int, db: Session = Depends(get_db)):
    if not db.query(Auditoria).get(aid):
        raise HTTPException(404, "Auditoría no encontrada")
    return _listar_material(aid)


@router.post("/auditorias/{aid}/material")
async def subir_material(aid: int, archivos: list[UploadFile] = File(...),
                         db: Session = Depends(get_db)):
    """Sube uno o más archivos (fotos). Las imágenes se comprimen y todo se
    guarda dentro de un único .zip por auditoría."""
    if not db.query(Auditoria).get(aid):
        raise HTTPException(404, "Auditoría no encontrada")

    contenido = _leer_zip(aid)
    agregados = 0
    for up in archivos:
        raw = await up.read()
        if not raw:
            continue
        if len(raw) > MAX_MB_ARCHIVO * 1024 * 1024:
            raise HTTPException(400, f"'{up.filename}' supera los {MAX_MB_ARCHIVO} MB")
        nombre_seguro = re.sub(r"[^\w.\-]", "_", up.filename or "archivo")
        data, nombre = _comprimir_imagen(raw, nombre_seguro)
        base, ext = os.path.splitext(nombre)
        final, k = nombre, 1
        while final in contenido:
            final = f"{base}_{k}{ext}"
            k += 1
        contenido[final] = data
        agregados += 1

    _escribir_zip(aid, contenido)
    return {"ok": True, "agregados": agregados, "archivos": _listar_material(aid)}


@router.get("/auditorias/{aid}/material/archivo")
def descargar_material(aid: int, nombre: str, db: Session = Depends(get_db)):
    """Descarga un archivo individual ya descomprimido."""
    zp = _zip_path(aid)
    if not os.path.exists(zp):
        raise HTTPException(404, "Sin material adjunto")
    with zipfile.ZipFile(zp) as z:
        if nombre not in z.namelist():
            raise HTTPException(404, "Archivo no encontrado")
        data = z.read(nombre)
    media = "image/jpeg" if nombre.lower().endswith((".jpg", ".jpeg")) else "application/octet-stream"
    return Response(content=data, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@router.get("/auditorias/{aid}/material/zip")
def descargar_material_zip(aid: int, db: Session = Depends(get_db)):
    """Descarga todo el material en un único .zip."""
    zp = _zip_path(aid)
    if not os.path.exists(zp):
        raise HTTPException(404, "Sin material adjunto")
    return FileResponse(zp, media_type="application/zip",
                        filename=f"material_auditoria_{aid}.zip")


@router.delete("/auditorias/{aid}/material")
def borrar_material(aid: int, nombre: str, db: Session = Depends(get_db)):
    contenido = _leer_zip(aid)
    if nombre not in contenido:
        raise HTTPException(404, "Archivo no encontrado")
    del contenido[nombre]
    _escribir_zip(aid, contenido)
    return {"ok": True, "archivos": _listar_material(aid)}


# ── Sanidad ──────────────────────────────────────────────────────────────────

@router.get("/sanidad")
def listar_sanidad(q: str = "", db: Session = Depends(get_db)):
    query = db.query(Sanidad)
    if q.strip():
        b = q.strip()
        query = query.filter(
            Sanidad.codigo_establecimiento.ilike(f"%{b}%") |
            Sanidad.apellido_titular.ilike(f"%{b}%") |
            Sanidad.nombre_titular.ilike(f"%{b}%"))
    rows = query.order_by(Sanidad.codigo_establecimiento).all()
    return [{
        "id": s.codigo_sanidad,
        "codigo_establecimiento": s.codigo_establecimiento,
        "establecimiento": (s.establecimiento.nombre_establecimiento or "").title()
                           if s.establecimiento else "",
        "titular": f"{(s.apellido_titular or '').title()} {(s.nombre_titular or '').title()}".strip(),
        "venc_titular": format_date(s.venc_libreta_titular),
        "libreta": bool(s.libreta_sanitaria),
        "carnet": bool(s.carnet_manipulador),
        "curso_bpm": bool(s.inscripto_curso_bpm),
    } for s in rows]


@router.get("/sanidad/{sid}")
def detalle_sanidad(sid: int, db: Session = Depends(get_db)):
    s = db.query(Sanidad).get(sid)
    if not s:
        raise HTTPException(404, "Registro no encontrado")
    return {
        "id": s.codigo_sanidad,
        "codigo_establecimiento": s.codigo_establecimiento or "",
        "apellido_titular": s.apellido_titular or "",
        "nombre_titular": s.nombre_titular or "",
        "venc_libreta_titular": iso_date(s.venc_libreta_titular),
        "apellido_empleado1": s.apellido_empleado1 or "",
        "nombre_empleado1": s.nombre_empleado1 or "",
        "venc_libreta_empleado1": iso_date(s.venc_libreta_empleado1),
        "apellido_empleado2": s.apellido_empleado2 or "",
        "nombre_empleado2": s.nombre_empleado2 or "",
        "venc_libreta_empleado2": iso_date(s.venc_libreta_empleado2),
        "libreta_sanitaria": bool(s.libreta_sanitaria),
        "carnet_manipulador": bool(s.carnet_manipulador),
        "certificado_manipulador": bool(s.certificado_manipulador),
        "inscripto_curso_bpm": bool(s.inscripto_curso_bpm),
    }


class SanidadIn(BaseModel):
    codigo_establecimiento: str
    apellido_titular: str = ""
    nombre_titular: str = ""
    venc_libreta_titular: str = ""
    apellido_empleado1: str = ""
    nombre_empleado1: str = ""
    venc_libreta_empleado1: str = ""
    apellido_empleado2: str = ""
    nombre_empleado2: str = ""
    venc_libreta_empleado2: str = ""
    libreta_sanitaria: bool = False
    carnet_manipulador: bool = False
    certificado_manipulador: bool = False
    inscripto_curso_bpm: bool = False


def _aplicar_san(s: Sanidad, data: SanidadIn):
    s.codigo_establecimiento = data.codigo_establecimiento
    s.apellido_titular = data.apellido_titular
    s.nombre_titular = data.nombre_titular
    s.venc_libreta_titular = parse_date_str(data.venc_libreta_titular)
    s.apellido_empleado1 = data.apellido_empleado1
    s.nombre_empleado1 = data.nombre_empleado1
    s.venc_libreta_empleado1 = parse_date_str(data.venc_libreta_empleado1)
    s.apellido_empleado2 = data.apellido_empleado2
    s.nombre_empleado2 = data.nombre_empleado2
    s.venc_libreta_empleado2 = parse_date_str(data.venc_libreta_empleado2)
    s.libreta_sanitaria = data.libreta_sanitaria
    s.carnet_manipulador = data.carnet_manipulador
    s.certificado_manipulador = data.certificado_manipulador
    s.inscripto_curso_bpm = data.inscripto_curso_bpm


@router.post("/sanidad")
def crear_sanidad(data: SanidadIn, db: Session = Depends(get_db)):
    if not data.codigo_establecimiento:
        raise HTTPException(400, "Seleccioná un establecimiento")
    s = Sanidad()
    _aplicar_san(s, data)
    db.add(s)
    db.commit()
    return {"ok": True, "id": s.codigo_sanidad}


@router.put("/sanidad/{sid}")
def actualizar_sanidad(sid: int, data: SanidadIn, db: Session = Depends(get_db)):
    s = db.query(Sanidad).get(sid)
    if not s:
        raise HTTPException(404, "Registro no encontrado")
    _aplicar_san(s, data)
    db.commit()
    return {"ok": True}


@router.delete("/sanidad/{sid}")
def eliminar_sanidad(sid: int, db: Session = Depends(get_db)):
    s = db.query(Sanidad).get(sid)
    if not s:
        raise HTTPException(404, "Registro no encontrado")
    db.delete(s)
    db.commit()
    return {"ok": True}
