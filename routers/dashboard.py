"""Dashboard — estadísticas y alertas (espejo de ui/dashboard.py)."""
from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import Establecimiento, Inscripto, Deuda, Auditoria, Sanidad
from utils.deps import get_current_user

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"],
                   dependencies=[Depends(get_current_user)])


@router.get("")
def stats(db: Session = Depends(get_db)):
    hoy = datetime.now()

    total_estab  = db.query(Establecimiento).filter_by(baja=False).count()
    total_bajas  = db.query(Establecimiento).filter_by(baja=True).count()
    total_inscr  = db.query(Inscripto).count()
    total_deudas = db.query(Deuda).filter_by(pago=False).count()
    total_audits = db.query(Auditoria).count()
    saldo = db.query(
        func.sum(Deuda.importe - Deuda.monto_abonado)
    ).filter(Deuda.pago == False).scalar() or 0.0

    morosos = (db.query(Establecimiento).join(Deuda)
               .filter(Deuda.pago == False, Deuda.vencimiento < hoy)
               .distinct().limit(25).all())

    alertas_sanidad = []
    rows = db.query(Sanidad).filter(or_(
        Sanidad.venc_libreta_titular < hoy,
        Sanidad.venc_libreta_empleado1 < hoy,
        Sanidad.venc_libreta_empleado2 < hoy,
    )).limit(15).all()
    for s in rows:
        nombre = (s.establecimiento.nombre_establecimiento or "").title() \
                 if s.establecimiento else "Desconocido"
        for venc, persona in [
            (s.venc_libreta_titular, f"Titular: {s.apellido_titular or 'S/N'}"),
            (s.venc_libreta_empleado1, f"Emp 1: {s.apellido_empleado1 or 'S/N'}"),
            (s.venc_libreta_empleado2, f"Emp 2: {s.apellido_empleado2 or 'S/N'}"),
        ]:
            if venc and venc < hoy:
                alertas_sanidad.append({
                    "codigo": s.codigo_establecimiento,
                    "establecimiento": nombre,
                    "persona": persona,
                    "vence": venc.strftime("%d/%m/%Y"),
                })

    return {
        "establecimientos_activos": total_estab,
        "establecimientos_baja": total_bajas,
        "inscriptos": total_inscr,
        "deudas_impagas": total_deudas,
        "auditorias": total_audits,
        "saldo_adeudado": saldo,
        "morosos": [{"codigo": e.codigo_establecimiento,
                     "nombre": (e.nombre_establecimiento or "").title()}
                    for e in morosos],
        "alertas_sanidad": alertas_sanidad,
        "actualizado": hoy.strftime("%d/%m/%Y %H:%M"),
    }
