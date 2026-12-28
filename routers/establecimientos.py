"""CRUD de Establecimientos — espejo del módulo Tkinter ui/establecimientos.py."""
import os
import re
from datetime import datetime

from fastapi import (APIRouter, Depends, File, Form, HTTPException, UploadFile)
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database.connection import DB_DIR, get_db
from database.models import (Establecimiento, Inscripto, Rubro, Anexo1, Anexo2,
                             Anexo3, Deuda, Emision, SolicitudBaja)
from utils.deps import get_current_user
from utils.helpers import parse_date_str, format_date, iso_date

# Escaneos de las actas multifunción que respaldan cada baja.
ACTAS_DIR = os.path.join(DB_DIR, "actas_baja")

router = APIRouter(prefix="/api/establecimientos", tags=["establecimientos"],
                   dependencies=[Depends(get_current_user)])


class InscriptoNuevo(BaseModel):
    apellido_razonsocial: str
    nombres: str = ""
    numero_documento: str = ""
    numero_identificacion: str = ""
    domicilio: str = ""
    localidad: str = ""
    telefono: str = ""
    correo: str = ""


class EstablecimientoIn(BaseModel):
    nombre_establecimiento: str
    estado_tramite: str | None = None
    codigo_inscripcion: int | None = None
    inscripto_nuevo: InscriptoNuevo | None = None
    domicilio_establecimiento: str = ""
    numero_establecimiento: str = ""
    localidad_establecimiento: str = ""
    codigo_postal: str = ""
    provincia_establecimiento: str = ""
    telefono_establecimiento: str = ""
    fecha_certificado: str = ""
    solicitudes: str = ""
    observaciones: str = ""
    rubro_id: int | None = None
    monto: float = 0.0
    anexo1_id: int | None = None
    monto1: float = 0.0
    anexo2_id: int | None = None
    monto2: float = 0.0
    anexo3_id: int | None = None
    monto3: float = 0.0
    pago_express: bool = False  # solo aplica en el alta


def _serializar(e: Establecimiento) -> dict:
    return {
        "codigo": e.codigo_establecimiento,
        "nombre": (e.nombre_establecimiento or "").title(),
        "titular": e.inscripto.nombre_completo.title() if e.inscripto else "",
        "codigo_inscripcion": e.codigo_inscripcion,
        "domicilio": f"{e.domicilio_establecimiento or ''} {e.numero_establecimiento or ''}".strip(),
        "rubro": e.rubro_rel.nombre if e.rubro_rel else "—",
        "estado": e.estado_tramite or "—",
        "monto_total": e.monto_total,
        "baja": bool(e.baja),
    }


@router.get("")
def listar(q: str = "", incluir_bajas: bool = False, db: Session = Depends(get_db)):
    query = db.query(Establecimiento)
    if not incluir_bajas:
        query = query.filter(Establecimiento.baja == False)
    if q.strip():
        b = q.strip()
        query = query.filter(
            Establecimiento.nombre_establecimiento.ilike(f"%{b}%") |
            Establecimiento.codigo_establecimiento.ilike(f"%{b}%") |
            Establecimiento.domicilio_establecimiento.ilike(f"%{b}%")
        )
    # Orden descendente por número de código: los últimos (más altos) arriba
    from sqlalchemy import cast, Integer, func
    rows = query.order_by(
        cast(func.substr(Establecimiento.codigo_establecimiento, 4), Integer).desc()
    ).all()
    return [_serializar(e) for e in rows]


@router.get("/proximo-codigo")
def proximo_codigo(db: Session = Depends(get_db)):
    ultimo = (db.query(Establecimiento)
              .order_by(Establecimiento.codigo_establecimiento.desc()).first())
    num = int(''.join(filter(str.isdigit, ultimo.codigo_establecimiento))) if ultimo else 0
    cod = f"EST{num + 1:03d}"
    while db.query(Establecimiento).get(cod):
        num += 1
        cod = f"EST{num + 1:03d}"
    return {"codigo": cod}


@router.get("/{codigo}")
def detalle(codigo: str, db: Session = Depends(get_db)):
    e = db.query(Establecimiento).get(codigo.upper())
    if not e:
        raise HTTPException(404, "Establecimiento no encontrado")
    base = _serializar(e)
    base.update({
        "nombre_establecimiento": e.nombre_establecimiento or "",
        "domicilio_establecimiento": e.domicilio_establecimiento or "",
        "numero_establecimiento": e.numero_establecimiento or "",
        "localidad_establecimiento": e.localidad_establecimiento or "",
        "codigo_postal": str(e.codigo_postal or ""),
        "provincia_establecimiento": e.provincia_establecimiento or "",
        "telefono_establecimiento": e.telefono_establecimiento or "",
        "fecha_certificado": iso_date(e.fecha_certificado),
        "solicitudes": e.solicitudes or "",
        "observaciones": e.observaciones or "",
        "rubro_id": e.rubro_id, "monto": e.monto or 0,
        "anexo1_id": e.anexo1_id, "monto1": e.monto1 or 0,
        "anexo2_id": e.anexo2_id, "monto2": e.monto2 or 0,
        "anexo3_id": e.anexo3_id, "monto3": e.monto3 or 0,
        "estado_tramite": e.estado_tramite or "",
        "solicitudes_baja": [_serializar_solicitud(sb)
                             for sb in e.solicitudes_baja],
    })
    return base


def _aplicar(e: Establecimiento, data: EstablecimientoIn, db: Session):
    e.nombre_establecimiento    = data.nombre_establecimiento.strip().upper()
    e.estado_tramite            = data.estado_tramite or None
    e.domicilio_establecimiento = data.domicilio_establecimiento
    e.numero_establecimiento    = data.numero_establecimiento
    e.localidad_establecimiento = data.localidad_establecimiento
    e.provincia_establecimiento = data.provincia_establecimiento
    e.telefono_establecimiento  = data.telefono_establecimiento
    e.fecha_certificado         = parse_date_str(data.fecha_certificado)
    e.solicitudes               = data.solicitudes
    e.observaciones             = data.observaciones
    e.codigo_postal             = int(data.codigo_postal) if data.codigo_postal.isdigit() else None
    e.rubro_id, e.monto   = data.rubro_id, data.monto
    e.anexo1_id, e.monto1 = data.anexo1_id, data.monto1
    e.anexo2_id, e.monto2 = data.anexo2_id, data.monto2
    e.anexo3_id, e.monto3 = data.anexo3_id, data.monto3

    if data.inscripto_nuevo and data.inscripto_nuevo.apellido_razonsocial.strip():
        ni = data.inscripto_nuevo
        nuevo = Inscripto(
            apellido_razonsocial=ni.apellido_razonsocial.strip().upper(),
            nombres=ni.nombres.strip().upper(),
            numero_documento=ni.numero_documento,
            numero_identificacion=ni.numero_identificacion,
            domicilio=ni.domicilio, localidad=ni.localidad,
            telefono=ni.telefono, correo=ni.correo.lower(),
        )
        db.add(nuevo)
        db.flush()
        e.codigo_inscripcion = nuevo.codigo_inscripcion
    else:
        e.codigo_inscripcion = data.codigo_inscripcion


@router.post("")
def crear(data: EstablecimientoIn, db: Session = Depends(get_db)):
    if not data.nombre_establecimiento.strip():
        raise HTTPException(400, "El nombre es obligatorio")
    if not data.rubro_id:
        raise HTTPException(400, "Asigná un rubro principal antes de guardar, "
                                 "para que la deuda inicial se genere correctamente.")
    codigo = proximo_codigo(db)["codigo"]
    e = Establecimiento(codigo_establecimiento=codigo)
    db.add(e)
    _aplicar(e, data, db)

    # Deuda inicial automática (espejo del alta de escritorio, con Pago Express)
    ahora = datetime.now()
    periodo = 1 if ahora.month <= 6 else 2
    emision = db.query(Emision).get(f"{periodo}-{ahora.year}")
    importe_total = (data.monto or 0) + (data.monto1 or 0) + (data.monto2 or 0) + (data.monto3 or 0)
    deuda = Deuda(
        codigo_establecimiento=codigo,
        anio=ahora.year, periodo=periodo,
        vencimiento=emision.vencimiento if emision else None,
        importe=importe_total,
        pago=data.pago_express,
        monto_abonado=importe_total if data.pago_express else 0.0,
        fecha_pago=ahora if data.pago_express else None,
        medio_pago="EFECTIVO" if data.pago_express else None,
    )
    db.add(deuda)
    db.commit()
    return {"ok": True, "codigo": codigo, "pago_express": data.pago_express,
            "importe_inicial": importe_total, "periodo": f"{periodo}/{ahora.year}"}


@router.put("/{codigo}")
def actualizar(codigo: str, data: EstablecimientoIn, db: Session = Depends(get_db)):
    e = db.query(Establecimiento).get(codigo.upper())
    if not e:
        raise HTTPException(404, "Establecimiento no encontrado")
    _aplicar(e, data, db)
    db.commit()
    return {"ok": True}


@router.post("/{codigo}/baja")
def dar_baja(codigo: str, db: Session = Depends(get_db)):
    e = db.query(Establecimiento).get(codigo.upper())
    if not e:
        raise HTTPException(404, "Establecimiento no encontrado")
    e.baja = True
    db.commit()
    return {"ok": True}


@router.post("/{codigo}/alta")
def dar_alta(codigo: str, db: Session = Depends(get_db)):
    e = db.query(Establecimiento).get(codigo.upper())
    if not e:
        raise HTTPException(404, "Establecimiento no encontrado")
    e.baja = False
    db.commit()
    return {"ok": True}


# ── Baja de rubros y anexos ──────────────────────────────────────────────────
# Cada ranura de la ficha se mapea a sus tres campos y a su catálogo.
RANURAS = {
    "rubro":  ("rubro_id",  "monto",  Rubro,  "Rubro principal"),
    "anexo1": ("anexo1_id", "monto1", Anexo1, "Anexo 1"),
    "anexo2": ("anexo2_id", "monto2", Anexo2, "Anexo 2"),
    "anexo3": ("anexo3_id", "monto3", Anexo3, "Anexo 3"),
}


def _quien(usuario) -> str | None:
    """Nombre del operador que firma la acción.

    ``get_current_user`` devuelve el payload del token, que es un dict con el
    usuario en ``sub``."""
    if isinstance(usuario, dict):
        return usuario.get("sub")
    return getattr(usuario, "username", None)


def _etiqueta_alcance(alcance: str) -> str:
    if alcance == "negocio":
        return "Negocio completo"
    return RANURAS.get(alcance, (None, None, None, alcance))[3]


def _serializar_solicitud(sb: SolicitudBaja) -> dict:
    return {
        "id": sb.id, "alcance": sb.alcance,
        "etiqueta": _etiqueta_alcance(sb.alcance),
        "nombre": sb.rubro_nombre or "", "monto": sb.monto or 0.0,
        "estado": sb.estado, "motivo": sb.motivo or "",
        "fecha_solicitud": format_date(sb.fecha_solicitud),
        "acta_numero": sb.acta_numero or "",
        "acta_fecha": format_date(sb.acta_fecha),
        "tiene_acta": bool(sb.acta_archivo),
        "resolucion_obs": sb.resolucion_obs or "",
        "resuelto_en": format_date(sb.resuelto_en),
    }


class SolicitudBajaIn(BaseModel):
    alcance: str                 # negocio | rubro | anexo1 | anexo2 | anexo3
    motivo: str = ""


@router.get("/{codigo}/solicitudes-baja")
def listar_solicitudes_baja(codigo: str, db: Session = Depends(get_db)):
    e = db.query(Establecimiento).get(codigo.upper())
    if not e:
        raise HTTPException(404, "Establecimiento no encontrado")
    return [_serializar_solicitud(sb) for sb in e.solicitudes_baja]


@router.post("/{codigo}/solicitudes-baja")
def crear_solicitud_baja(codigo: str, data: SolicitudBajaIn,
                         db: Session = Depends(get_db),
                         usuario=Depends(get_current_user)):
    """Primer paso: se pide la baja y la ficha queda EN ESPERA.

    No cambia nada de la ficha todavía — el rubro se sigue facturando hasta
    que el acta multifunción confirme la baja."""
    e = db.query(Establecimiento).get(codigo.upper())
    if not e:
        raise HTTPException(404, "Establecimiento no encontrado")

    alcance = (data.alcance or "").strip()
    if alcance != "negocio" and alcance not in RANURAS:
        raise HTTPException(400, f"Alcance desconocido: {alcance}")

    pendiente = [sb for sb in e.solicitudes_baja
                 if sb.estado == SolicitudBaja.EN_ESPERA and sb.alcance == alcance]
    if pendiente:
        raise HTTPException(400,
                            f"Ya hay una solicitud en espera para "
                            f"{_etiqueta_alcance(alcance)}.")

    rubro_id = rubro_nombre = None
    monto = 0.0
    if alcance == "negocio":
        if e.baja:
            raise HTTPException(400, "El establecimiento ya está dado de baja.")
        rubro_nombre = (e.nombre_establecimiento or "").upper()
        monto = e.monto_total
    else:
        campo_id, campo_monto, modelo, etiqueta = RANURAS[alcance]
        rubro_id = getattr(e, campo_id)
        if not rubro_id:
            raise HTTPException(400, f"{etiqueta} no tiene ningún rubro cargado.")
        cat = db.query(modelo).get(rubro_id)
        rubro_nombre = cat.nombre if cat else ""
        monto = getattr(e, campo_monto) or 0.0

    sb = SolicitudBaja(
        codigo_establecimiento=e.codigo_establecimiento,
        alcance=alcance, rubro_id=rubro_id, rubro_nombre=rubro_nombre,
        monto=monto, estado=SolicitudBaja.EN_ESPERA,
        fecha_solicitud=datetime.now(),
        motivo=(data.motivo or "").strip() or None,
        usuario_solicitud=_quien(usuario),
    )
    db.add(sb)
    db.commit()
    return {"ok": True, "solicitud": _serializar_solicitud(sb)}


@router.post("/{codigo}/solicitudes-baja/{sid}/acta")
async def cargar_acta_y_resolver(
        codigo: str, sid: int,
        da_de_baja: bool = Form(...),
        acta_numero: str = Form(""),
        acta_fecha: str = Form(""),
        observaciones: str = Form(""),
        archivo: UploadFile = File(None),
        db: Session = Depends(get_db),
        usuario=Depends(get_current_user)):
    """Segundo paso: se carga el acta multifunción escaneada y se resuelve.

    Con ``da_de_baja`` en verdadero se libera la ranura (o se da de baja el
    establecimiento completo) y la solicitud pasa a BAJA. Con falso queda
    RECHAZADA y la ficha no se toca. La fecha del acta es la que vale como
    fecha de baja en el certificado."""
    e = db.query(Establecimiento).get(codigo.upper())
    if not e:
        raise HTTPException(404, "Establecimiento no encontrado")
    sb = db.query(SolicitudBaja).get(sid)
    if not sb or sb.codigo_establecimiento != e.codigo_establecimiento:
        raise HTTPException(404, "Solicitud no encontrada")
    if sb.estado != SolicitudBaja.EN_ESPERA:
        raise HTTPException(400, f"La solicitud ya está {sb.estado}.")

    if archivo is not None and archivo.filename:
        raw = await archivo.read()
        if raw:
            if len(raw) > 15 * 1024 * 1024:
                raise HTTPException(400, "El escaneo supera los 15 MB")
            seguro = re.sub(r"[^\w.\-]", "_", archivo.filename)
            nombre = f"acta_baja_{e.codigo_establecimiento}_{sb.id}_{seguro}"
            os.makedirs(ACTAS_DIR, exist_ok=True)
            with open(os.path.join(ACTAS_DIR, nombre), "wb") as fh:
                fh.write(raw)
            sb.acta_archivo = nombre

    sb.acta_numero = (acta_numero or "").strip() or None
    sb.acta_fecha = parse_date_str(acta_fecha) or datetime.now()
    sb.resolucion_obs = (observaciones or "").strip() or None
    sb.resuelto_en = datetime.now()
    sb.usuario_resolucion = _quien(usuario)

    if da_de_baja:
        sb.estado = SolicitudBaja.BAJA
        if sb.alcance == "negocio":
            e.baja = True
            e.estado_tramite = "BAJA"
        else:
            campo_id, campo_monto, _, _ = RANURAS[sb.alcance]
            setattr(e, campo_id, None)
            setattr(e, campo_monto, 0.0)
        if sb.acta_numero and str(sb.acta_numero).isdigit():
            e.acta_multinfuncion = int(sb.acta_numero)
    else:
        sb.estado = SolicitudBaja.RECHAZADA
    db.commit()

    impagas = (db.query(Deuda)
               .filter(Deuda.codigo_establecimiento == e.codigo_establecimiento,
                       Deuda.pago == False)                     # noqa: E712
               .count())
    return {"ok": True, "solicitud": _serializar_solicitud(sb),
            "monto_total": e.monto_total, "baja": bool(e.baja),
            "deudas_impagas_sin_tocar": impagas}


@router.get("/{codigo}/solicitudes-baja/{sid}/acta")
def descargar_acta(codigo: str, sid: int, db: Session = Depends(get_db)):
    """Devuelve el escaneo del acta multifunción."""
    sb = db.query(SolicitudBaja).get(sid)
    if not sb or sb.codigo_establecimiento != codigo.upper():
        raise HTTPException(404, "Solicitud no encontrada")
    if not sb.acta_archivo:
        raise HTTPException(404, "La solicitud no tiene acta cargada")
    ruta = os.path.join(ACTAS_DIR, sb.acta_archivo)
    if not os.path.exists(ruta):
        raise HTTPException(404, "No se encuentra el archivo del acta")
    return FileResponse(ruta, filename=sb.acta_archivo,
                        content_disposition_type="inline")


@router.delete("/{codigo}/solicitudes-baja/{sid}")
def anular_solicitud_baja(codigo: str, sid: int, db: Session = Depends(get_db)):
    """Anula una solicitud EN ESPERA, o revierte una baja ya resuelta.

    Al revertir una baja se devuelve el rubro a su ranura, o se reactiva el
    establecimiento si el alcance era el negocio completo."""
    e = db.query(Establecimiento).get(codigo.upper())
    if not e:
        raise HTTPException(404, "Establecimiento no encontrado")
    sb = db.query(SolicitudBaja).get(sid)
    if not sb or sb.codigo_establecimiento != e.codigo_establecimiento:
        raise HTTPException(404, "Solicitud no encontrada")

    if sb.estado == SolicitudBaja.BAJA:
        if sb.alcance == "negocio":
            e.baja = False
            if (e.estado_tramite or "") == "BAJA":
                e.estado_tramite = None
        else:
            campo_id, campo_monto, _, etiqueta = RANURAS[sb.alcance]
            if getattr(e, campo_id):
                raise HTTPException(400,
                                    f"{etiqueta} ya tiene otro rubro cargado. "
                                    f"Liberalo antes de revertir esta baja.")
            setattr(e, campo_id, sb.rubro_id)
            setattr(e, campo_monto, sb.monto or 0.0)

    if sb.acta_archivo:
        ruta = os.path.join(ACTAS_DIR, sb.acta_archivo)
        if os.path.exists(ruta):
            os.remove(ruta)
    db.delete(sb)
    db.commit()
    return {"ok": True, "monto_total": e.monto_total, "baja": bool(e.baja)}



@router.delete("/{codigo}")
def eliminar(codigo: str, db: Session = Depends(get_db)):
    e = db.query(Establecimiento).get(codigo.upper())
    if not e:
        raise HTTPException(404, "Establecimiento no encontrado")
    db.delete(e)
    db.commit()
    return {"ok": True}


# ── Documentos PDF del establecimiento ───────────────────────────────────────

@router.get("/{codigo}/pdf/{tipo}")
def pdf_establecimiento(codigo: str, tipo: str, rubro: str = None,
                        solicitud_id: int = None,
                        db: Session = Depends(get_db)):
    from utils.pdf_generator import (
        _auto_path, doc_certificado_inscripcion, doc_recibo_inicio_tramite,
        doc_recibo_tasa_inscripcion, doc_detalle_deuda, doc_solicitud_inscripcion,
        doc_certificado_baja, doc_solicitud_baja, doc_baja_rubro,
    )
    codigo = codigo.upper()
    e = db.query(Establecimiento).get(codigo)
    if not e:
        raise HTTPException(404, "Establecimiento no encontrado")

    if tipo == "certificado":
        path = _auto_path(f"certificado_{codigo}.pdf")
        doc_certificado_inscripcion(db, path, codigo)
    elif tipo == "inicio":
        if not e.codigo_inscripcion:
            raise HTTPException(400, "El establecimiento no tiene inscripto asignado")
        path = _auto_path(f"recibo_inicio_{codigo}.pdf")
        doc_recibo_inicio_tramite(db, path, e.codigo_inscripcion)
    elif tipo == "tasa":
        path = _auto_path(f"tasa_{codigo}.pdf")
        doc_recibo_tasa_inscripcion(db, path, codigo)
    elif tipo == "deuda":
        path = _auto_path(f"deuda_{codigo}.pdf")
        doc_detalle_deuda(db, path, codigo, solo_impagas=True)
    elif tipo == "solicitud":
        path = _auto_path(f"solicitud_{codigo}.pdf")
        doc_solicitud_inscripcion(db, path, codigo)
    elif tipo == "certificado_baja":
        path = _auto_path(f"certificado_baja_{codigo}.pdf")
        doc_certificado_baja(db, path, codigo)
    elif tipo == "solicitud_baja":
        path = _auto_path(f"solicitud_baja_{codigo}.pdf")
        doc_solicitud_baja(db, path, codigo, solicitud_id=solicitud_id)
    elif tipo == "baja_rubro":
        if not solicitud_id and not rubro:
            raise HTTPException(400, "Debe indicar la solicitud o el rubro a certificar")
        if solicitud_id:
            sb = db.query(SolicitudBaja).get(solicitud_id)
            if not sb or sb.codigo_establecimiento != codigo:
                raise HTTPException(404, "Solicitud no encontrada")
            if sb.estado != SolicitudBaja.BAJA:
                raise HTTPException(400,
                                    "La baja todavía no está confirmada: "
                                    "hay que cargar el acta multifunción.")
            rubro = sb.rubro_nombre or rubro or ""
        safe_rubro = "".join([c if c.isalnum() else "_" for c in (rubro or "")])
        path = _auto_path(f"baja_rubro_{codigo}_{safe_rubro}.pdf")
        doc_baja_rubro(db, path, codigo, rubro, solicitud_id=solicitud_id)
    else:
        raise HTTPException(400, f"Tipo de documento desconocido: {tipo}")

    import os
    return FileResponse(path, media_type="application/pdf",
                        filename=os.path.basename(path),
                        content_disposition_type="inline")
