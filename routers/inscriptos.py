"""Inscriptos / Titulares — espejo de ui/inscriptos.py."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import Inscripto
from utils.deps import get_current_user
from utils.helpers import parse_date_str, iso_date, parse_float_str

router = APIRouter(prefix="/api/inscriptos", tags=["inscriptos"],
                   dependencies=[Depends(get_current_user)])


class InscriptoIn(BaseModel):
    apellido_razonsocial: str
    nombres: str = ""
    tipo_documento: str = "DNI"
    numero_documento: str = ""
    tipo_identificacion: str = "CUIT"
    numero_identificacion: str = ""
    domicilio: str = ""
    numero_domicilio: str = ""
    localidad: str = ""
    provincia: str = ""
    codigo_postal: str = ""
    telefono: str = ""
    telefono_movil: str = ""
    correo: str = ""
    fecha_inicio_tramite: str = ""
    monto_sellado: float = 0.0
    observaciones: str = ""


@router.get("")
def listar(q: str = "", db: Session = Depends(get_db)):
    query = db.query(Inscripto)
    if q.strip():
        b = q.strip()
        query = query.filter(
            Inscripto.apellido_razonsocial.ilike(f"%{b}%") |
            Inscripto.nombres.ilike(f"%{b}%") |
            Inscripto.numero_documento.ilike(f"%{b}%") |
            Inscripto.numero_identificacion.ilike(f"%{b}%")
        )
    # Los últimos inscriptos (códigos más altos) arriba
    rows = query.order_by(Inscripto.codigo_inscripcion.desc()).all()
    return [{
        "codigo": i.codigo_inscripcion,
        "apellido": (i.apellido_razonsocial or "").upper(),
        "nombres": (i.nombres or "").title(),
        # Solo mostrar el prefijo cuando hay número, si no "—"
        "documento": (f"{i.tipo_documento or 'DNI'}: {i.numero_documento}"
                      if (i.numero_documento or "").strip() else "—"),
        "cuit": (f"{i.tipo_identificacion or 'CUIT'}: {i.numero_identificacion}"
                 if (i.numero_identificacion or "").strip() else "—"),
        "localidad": (i.localidad or "").title() or "—",
        "telefono": i.telefono or i.telefono_movil or "—",
        "correo": i.correo or "—",
        "nombre_completo": i.nombre_completo.title(),
    } for i in rows]


@router.get("/{codigo}")
def detalle(codigo: int, db: Session = Depends(get_db)):
    i = db.query(Inscripto).get(codigo)
    if not i:
        raise HTTPException(404, "Inscripto no encontrado")
    return {
        "codigo": i.codigo_inscripcion,
        "apellido_razonsocial": i.apellido_razonsocial or "",
        "nombres": i.nombres or "",
        "tipo_documento": i.tipo_documento or "DNI",
        "numero_documento": i.numero_documento or "",
        "tipo_identificacion": i.tipo_identificacion or "CUIT",
        "numero_identificacion": i.numero_identificacion or "",
        "domicilio": i.domicilio or "",
        "numero_domicilio": i.numero_domicilio or "",
        "localidad": i.localidad or "",
        "provincia": i.provincia or "",
        "codigo_postal": i.codigo_postal or "",
        "telefono": i.telefono or "",
        "telefono_movil": i.telefono_movil or "",
        "correo": i.correo or "",
        "fecha_inicio_tramite": iso_date(i.fecha_inicio_tramite),
        "monto_sellado": i.monto_sellado or 0.0,
        "observaciones": i.observaciones or "",
    }


def _aplicar(i: Inscripto, data: InscriptoIn):
    i.apellido_razonsocial  = data.apellido_razonsocial.strip().upper()
    i.nombres               = data.nombres.strip().upper()
    i.tipo_documento        = data.tipo_documento.upper()
    i.numero_documento      = data.numero_documento
    i.tipo_identificacion   = data.tipo_identificacion.upper()
    i.numero_identificacion = data.numero_identificacion
    i.domicilio             = data.domicilio
    i.numero_domicilio      = data.numero_domicilio
    i.localidad             = data.localidad.upper()
    i.provincia             = data.provincia.upper()
    i.codigo_postal         = data.codigo_postal
    i.telefono              = data.telefono
    i.telefono_movil        = data.telefono_movil
    i.correo                = data.correo.lower()
    i.fecha_inicio_tramite  = parse_date_str(data.fecha_inicio_tramite)
    i.monto_sellado         = data.monto_sellado
    i.observaciones         = data.observaciones


@router.post("")
def crear(data: InscriptoIn, db: Session = Depends(get_db)):
    if not data.apellido_razonsocial.strip():
        raise HTTPException(400, "El apellido o razón social es obligatorio")
    i = Inscripto()
    _aplicar(i, data)
    db.add(i)
    db.commit()
    return {"ok": True, "codigo": i.codigo_inscripcion}


@router.put("/{codigo}")
def actualizar(codigo: int, data: InscriptoIn, db: Session = Depends(get_db)):
    i = db.query(Inscripto).get(codigo)
    if not i:
        raise HTTPException(404, "Inscripto no encontrado")
    _aplicar(i, data)
    db.commit()
    return {"ok": True}


@router.delete("/{codigo}")
def eliminar(codigo: int, db: Session = Depends(get_db)):
    i = db.query(Inscripto).get(codigo)
    if not i:
        raise HTTPException(404, "Inscripto no encontrado")
    if i.establecimientos:
        raise HTTPException(
            400,
            "El titular tiene establecimientos asociados. "
            "Reasigná los comercios antes de eliminarlo.")
    db.delete(i)
    db.commit()
    return {"ok": True}
