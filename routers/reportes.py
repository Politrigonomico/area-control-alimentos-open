"""Panel de Reportes — espejo de ui/reportes.py (4 reportes PDF)."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from database.connection import get_db
from utils.deps import get_current_user
from utils.helpers import parse_date_str

router = APIRouter(prefix="/api/reportes", tags=["reportes"],
                   dependencies=[Depends(get_current_user)])


def _file(path):
    import os
    return FileResponse(path, media_type="application/pdf",
                        filename=os.path.basename(path),
                        content_disposition_type="inline")


@router.get("/padron.pdf")
def padron(solo_activos: bool = True, db: Session = Depends(get_db)):
    from utils.pdf_reports import reporte_establecimientos
    from utils.pdf_generator import _auto_path
    path = _auto_path(f"padron_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf")
    reporte_establecimientos(db, path, solo_activos=solo_activos)
    return _file(path)


@router.get("/deudas.pdf")
def deudas(anio: str = "", solo_impagas: bool = False, db: Session = Depends(get_db)):
    from utils.pdf_reports import reporte_deudas
    from utils.pdf_generator import _auto_path
    a = int(anio) if anio.isdigit() else None
    path = _auto_path(f"deudas_{a or 'todas'}_{datetime.now().strftime('%H%M%S')}.pdf")
    reporte_deudas(db, path, anio=a, solo_impagas=solo_impagas)
    return _file(path)


@router.get("/ficha/{codigo}.pdf")
def ficha(codigo: str, db: Session = Depends(get_db)):
    from utils.pdf_reports import reporte_ficha_establecimiento
    from utils.pdf_generator import _auto_path
    path = _auto_path(f"ficha_{codigo.upper()}.pdf")
    try:
        reporte_ficha_establecimiento(db, path, codigo.upper())
    except ValueError as e:
        raise HTTPException(404, str(e))
    return _file(path)


@router.get("/auditorias.pdf")
def auditorias(desde: str = "", hasta: str = "", db: Session = Depends(get_db)):
    from utils.pdf_reports import reporte_auditorias
    from utils.pdf_generator import _auto_path
    path = _auto_path(f"auditorias_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf")
    reporte_auditorias(db, path,
                       fecha_desde=parse_date_str(desde),
                       fecha_hasta=parse_date_str(hasta))
    return _file(path)
