"""Deudas y Pagos — espejo de ui/deudas.py (pagos, moratorias, recibos)."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import Deuda, Emision, Establecimiento
from utils.deps import get_current_user
from utils.helpers import parse_date_str, format_date
from utils.emision_auto import (generar_deudas_periodo, periodo_int,
                                mapa_primera_deuda, periodo_alta,
                                clave_periodo, etiqueta_clave)
from utils.tasas import obtener_reglas_mora

router = APIRouter(prefix="/api/deudas", tags=["deudas"],
                   dependencies=[Depends(get_current_user)])


def _interes(d: Deuda, porcentaje_mensual: float = 3.0):
    """Interés por mora (3% mensual) — misma lógica del escritorio."""
    from utils.pdf_generator import _calcular_interes
    if not d.pago:
        if d.vencimiento:
            meses, _, actualizado = _calcular_interes(
                d.importe or 0.0, d.vencimiento, porcentaje_mensual)
            return meses, (actualizado - (d.importe or 0.0)), actualizado
        # Una deuda impaga sin vencimiento no genera mora, pero conserva todo
        # su nominal. monto_abonado no puede reemplazar el saldo de esa deuda.
        return 0, 0.0, (d.importe or 0.0)
    return 0, 0.0, (d.monto_abonado or d.importe or 0.0)


@router.get("")
def listar(anio: str = "", estado: str = "", q: str = "",
           db: Session = Depends(get_db)):
    query = (db.query(Deuda)
             .join(Establecimiento,
                   Deuda.codigo_establecimiento == Establecimiento.codigo_establecimiento,
                   isouter=True))
    if anio.isdigit():
        query = query.filter(Deuda.anio == int(anio))
    if estado == "impago":
        query = query.filter(Deuda.pago == False)
    elif estado == "pagado":
        query = query.filter(Deuda.pago == True)
    if q.strip():
        b = q.strip()
        query = query.filter(
            Deuda.codigo_establecimiento.ilike(f"%{b}%") |
            Establecimiento.nombre_establecimiento.ilike(f"%{b}%")
        )
    # Las últimas deudas (período y código más altos) arriba
    deudas = query.order_by(Deuda.anio.desc(), Deuda.periodo.desc(),
                            Deuda.codigo_deuda.desc()).all()

    reglas = obtener_reglas_mora(db)
    datos, total_deuda, total_saldo = [], 0.0, 0.0
    for d in deudas:
        meses, interes, actualizado = _interes(d, reglas.deuda_mensual_pct)
        saldo = actualizado if not d.pago else 0.0
        total_deuda += d.importe or 0
        total_saldo += saldo
        datos.append({
            "id": d.codigo_deuda,
            "codigo": d.codigo_establecimiento,
            "nombre": (d.establecimiento.nombre_establecimiento or "").title()
                      if d.establecimiento else "",
            "anio": d.anio, "periodo": d.periodo,
            "vencimiento": format_date(d.vencimiento),
            "importe": d.importe or 0,
            "pagado": bool(d.pago),
            "saldo": saldo,
            "meses_mora": meses,
            "interes": interes,
            "fecha_pago": format_date(d.fecha_pago),
            "medio_pago": d.medio_pago or "",
        })
    return {"deudas": datos, "total_emitido": total_deuda,
            "total_adeudado": total_saldo, "registros": len(datos)}


@router.get("/resumen")
def resumen(q: str = "", solo_con_deuda: bool = True, db: Session = Depends(get_db)):
    """Agrupa las deudas por establecimiento: saldo total adeudado y cantidades.
    Es la vista principal del módulo (una fila por establecimiento)."""
    query = (db.query(Deuda)
             .join(Establecimiento,
                   Deuda.codigo_establecimiento == Establecimiento.codigo_establecimiento,
                   isouter=True))
    if q.strip():
        b = q.strip()
        query = query.filter(
            Deuda.codigo_establecimiento.ilike(f"%{b}%") |
            Establecimiento.nombre_establecimiento.ilike(f"%{b}%"))
    filas = query.all()
    reglas = obtener_reglas_mora(db)
    agrupadas = {}
    for deuda in filas:
        codigo = deuda.codigo_establecimiento
        item = agrupadas.setdefault(codigo, {
            "codigo": codigo,
            "nombre": ((deuda.establecimiento.nombre_establecimiento or "").title()
                       if deuda.establecimiento else (codigo or "")),
            "cant_total": 0,
            "cant_impagas": 0,
            "saldo": 0.0,
        })
        item["cant_total"] += 1
        if not deuda.pago:
            item["cant_impagas"] += 1
            item["saldo"] += _interes(deuda, reglas.deuda_mensual_pct)[2]
    datos = []
    total_general = 0.0
    for item in agrupadas.values():
        saldo = float(item["saldo"] or 0.0)
        if solo_con_deuda and saldo <= 0.009:
            continue
        total_general += saldo
        datos.append(item)
    def _num(cod):
        dig = "".join(ch for ch in (cod or "") if ch.isdigit())
        return int(dig) if dig else -1
    datos.sort(key=lambda d: _num(d["codigo"]), reverse=True)
    return {"establecimientos": datos, "total_general": total_general,
            "registros": len(datos)}


@router.get("/establecimiento/{codigo}")
def deudas_establecimiento(codigo: str, db: Session = Depends(get_db)):
    """Cuenta corriente de un establecimiento: impagas (con interés) y pagas."""
    codigo = codigo.upper()
    e = db.query(Establecimiento).get(codigo)
    nombre = (e.nombre_establecimiento or "").title() if e else codigo
    filas = (db.query(Deuda)
             .filter(Deuda.codigo_establecimiento == codigo)
             .order_by(Deuda.anio.desc(), Deuda.periodo.desc()).all())
    reglas = obtener_reglas_mora(db)
    impagas, pagas, saldo_total = [], [], 0.0
    for d in filas:
        if d.pago:
            pagas.append({
                "id": d.codigo_deuda,
                "periodo": f"{d.periodo}/{d.anio}",
                "anio": d.anio, "nro_periodo": d.periodo,
                "importe": d.importe or 0.0,
                "fecha_pago": format_date(d.fecha_pago),
                "medio_pago": d.medio_pago or "",
                "monto_abonado": d.monto_abonado or 0.0,
            })
        else:
            meses, interes, total = _interes(d, reglas.deuda_mensual_pct)
            saldo_total += total
            impagas.append({
                "id": d.codigo_deuda,
                "periodo": f"{d.periodo}/{d.anio}",
                "anio": d.anio, "nro_periodo": d.periodo,
                "vencimiento": format_date(d.vencimiento),
                "nominal": d.importe or 0.0,
                "meses_mora": meses,
                "interes": interes,
                "total": total,
            })
    return {"codigo": codigo, "nombre": nombre,
            "impagas": impagas, "pagas": pagas,
            "saldo": saldo_total, "cant_impagas": len(impagas)}


@router.get("/establecimiento/{codigo}/periodos-faltantes")
def periodos_faltantes(codigo: str, db: Session = Depends(get_db)):
    """Períodos de emisión que este establecimiento NO tiene facturados.
    Alimenta el botón "Generar deuda" de la cuenta corriente, para no tener
    que buscar a ciegas qué boleta falta."""
    codigo = codigo.upper()
    estab = db.query(Establecimiento).get(codigo)
    if not estab:
        raise HTTPException(404, "Establecimiento no encontrado")

    existentes = {
        (anio, per) for anio, per in
        db.query(Deuda.anio, Deuda.periodo).filter_by(codigo_establecimiento=codigo)
    }
    # Desde qué período corresponde facturarle a este local. Todo lo anterior
    # no se ofrece: un comercio que abrió en 2026 no puede deber el P2 de 2014.
    primeras = mapa_primera_deuda(db, [codigo])
    alta, motivo_alta = periodo_alta(estab, primeras.get(codigo))
    anio_actual = datetime.now().year

    faltantes, anteriores = [], []
    for em in db.query(Emision).order_by(Emision.anio.desc(), Emision.periodo.desc()):
        per = periodo_int(em.periodo)
        if (em.anio, per) in existentes:
            continue
        item = {
            "id": em.id_emision,
            "anio": em.anio, "periodo": per,
            "etiqueta": f"{per}/{em.anio}",
            "vencimiento": format_date(em.vencimiento),
            # Los períodos del año en curso vienen tildados por defecto;
            # los viejos quedan destildados para no facturar retroactivo sin querer.
            "sugerido": em.anio >= anio_actual,
        }
        if clave_periodo(em.anio, per) < alta:
            item["sugerido"] = False
            anteriores.append(item)
        else:
            faltantes.append(item)

    return {"codigo": codigo,
            "nombre": (estab.nombre_establecimiento or "").title(),
            "baja": bool(estab.baja),
            "importe_actual": estab.monto_total,
            "alta": etiqueta_clave(alta),
            "alta_motivo": motivo_alta,
            "faltantes": faltantes,
            # Períodos previos al alta: no se ofrecen, pero quedan disponibles
            # por si hay que corregir un caso puntual a mano.
            "anteriores_al_alta": anteriores}


class GenerarIn(BaseModel):
    periodos: list[str]           # ids de emisión, ej. ["1-2026", "2-2026"]
    importe: float | None = None  # si se omite, usa las tasas del local
    forzar: bool = False          # permite emitir períodos anteriores al alta


@router.post("/establecimiento/{codigo}/generar")
def generar_para_establecimiento(codigo: str, data: GenerarIn,
                                 db: Session = Depends(get_db)):
    """Emite las boletas faltantes de UN establecimiento."""
    codigo = codigo.upper()
    estab = db.query(Establecimiento).get(codigo)
    if not estab:
        raise HTTPException(404, "Establecimiento no encontrado")
    if not data.periodos:
        raise HTTPException(400, "No se indicaron períodos")

    creadas, omitidas, previos = 0, 0, 0
    for eid in data.periodos:
        emision = db.query(Emision).get(eid)
        if not emision:
            continue
        if data.importe is None:
            r = generar_deudas_periodo(db, emision, codigos=[codigo],
                                       forzar=data.forzar)
            creadas += r["creadas"]
            omitidas += r["omitidas"]
            previos += r["previos_al_alta"]
            continue
        # Importe manual: se saltea la tasa guardada, pero igual no duplica.
        periodo = periodo_int(emision.periodo)
        existe = db.query(Deuda).filter_by(codigo_establecimiento=codigo,
                                           anio=emision.anio, periodo=periodo).first()
        if existe:
            omitidas += 1
            continue
        db.add(Deuda(codigo_establecimiento=codigo, anio=emision.anio,
                     periodo=periodo, vencimiento=emision.vencimiento,
                     importe=data.importe, pago=False, monto_abonado=0.0))
        creadas += 1
    db.commit()
    return {"ok": True, "creadas": creadas, "omitidas": omitidas,
            "previos_al_alta": previos}


@router.get("/preview-pago")
def preview_pago(ids: str, db: Session = Depends(get_db)):
    """Detalle de nominal + intereses de las deudas seleccionadas (para moratoria)."""
    id_list = [int(i) for i in ids.split(",") if i.strip().isdigit()]
    reglas = obtener_reglas_mora(db)
    items = []
    for did in id_list:
        d = db.query(Deuda).get(did)
        if not d:
            continue
        meses, interes, actualizado = _interes(d, reglas.deuda_mensual_pct)
        items.append({
            "id": d.codigo_deuda,
            "codigo": d.codigo_establecimiento,
            "nombre": (d.establecimiento.nombre_establecimiento or "").title()
                      if d.establecimiento else "",
            "periodo": f"{d.periodo}/{d.anio}",
            "nominal": d.importe or 0.0,
            "meses_mora": meses,
            "interes": interes,
            "total": actualizado,
            "pagado": bool(d.pago),
        })
    return {"items": items,
            "total_nominal": sum(i["nominal"] for i in items),
            "total_interes": sum(i["interes"] for i in items)}


class PagoIn(BaseModel):
    ids: list[int]
    descuento: float = 0.0       # % de descuento sobre intereses (moratoria)
    sin_interes: bool = False    # cobra solo el nominal (equivale a 100% de descuento)
    fecha_pago: str = ""
    medio_pago: str = "EFECTIVO"
    monto_abonado: float | None = None  # solo para pago individual manual


@router.post("/pagar")
def registrar_pago(data: PagoIn, db: Session = Depends(get_db)):
    if not data.ids:
        raise HTTPException(400, "No se indicaron deudas")
    desc = 100.0 if data.sin_interes else min(max(data.descuento, 0.0), 100.0)
    fecha = parse_date_str(data.fecha_pago) or datetime.now()
    reglas = obtener_reglas_mora(db)
    pagadas = 0
    for did in data.ids:
        d = db.query(Deuda).get(did)
        if not d:
            continue
        _, interes, _ = _interes(d, reglas.deuda_mensual_pct)
        total = (d.importe or 0.0) + interes * (1 - desc / 100.0)
        if data.monto_abonado is not None and len(data.ids) == 1:
            total = data.monto_abonado
        d.pago = True
        d.fecha_pago = fecha
        d.monto_abonado = round(total, 2)
        d.medio_pago = data.medio_pago or "EFECTIVO"
        pagadas += 1
    db.commit()
    return {"ok": True, "pagadas": pagadas}


class IdsIn(BaseModel):
    ids: list[int]


@router.post("/cancelar-pago")
def cancelar_pago(data: IdsIn, db: Session = Depends(get_db)):
    pagadas = db.query(Deuda).filter(Deuda.codigo_deuda.in_(data.ids),
                                     Deuda.pago == True).all()
    for d in pagadas:
        d.pago = False
        d.fecha_pago = None
        d.monto_abonado = 0.0
        d.medio_pago = None
    db.commit()
    return {"ok": True, "revertidas": len(pagadas)}


class DeudaIn(BaseModel):
    codigo_establecimiento: str
    anio: int
    periodo: int
    vencimiento: str = ""
    importe: float = 0.0


@router.post("")
def nueva_deuda(data: DeudaIn, db: Session = Depends(get_db)):
    if not db.query(Establecimiento).get(data.codigo_establecimiento.upper()):
        raise HTTPException(404, "Establecimiento no encontrado")
    d = Deuda(
        codigo_establecimiento=data.codigo_establecimiento.upper(),
        anio=data.anio, periodo=data.periodo,
        vencimiento=parse_date_str(data.vencimiento),
        importe=data.importe, pago=False, monto_abonado=0.0,
    )
    db.add(d)
    db.commit()
    return {"ok": True, "id": d.codigo_deuda}


@router.delete("/{deuda_id}")
def eliminar(deuda_id: int, db: Session = Depends(get_db)):
    d = db.query(Deuda).get(deuda_id)
    if not d:
        raise HTTPException(404, "Deuda no encontrada")
    db.delete(d)
    db.commit()
    return {"ok": True}


# ── PDFs ─────────────────────────────────────────────────────────────────────

@router.get("/pdf/recibo")
def pdf_recibo(ids: str, db: Session = Depends(get_db)):
    """Recibo/comprobante de las deudas seleccionadas."""
    from utils.pdf_generator import doc_recibo_transaccion, _auto_path
    id_list = [int(i) for i in ids.split(",") if i.strip().isdigit()]
    if not id_list:
        raise HTTPException(400, "No se indicaron deudas")
    d = db.query(Deuda).get(id_list[0])
    if not d:
        raise HTTPException(404, "Deuda no encontrada")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = _auto_path(f"recibo_transaccion_{d.codigo_establecimiento}_{ts}.pdf")
    doc_recibo_transaccion(db, path, id_list)
    import os
    return FileResponse(path, media_type="application/pdf",
                        filename=os.path.basename(path),
                        content_disposition_type="inline")


@router.get("/pdf/detalle/{codigo}")
def pdf_detalle(codigo: str, completo: bool = False,
                modo: str = "consolidada", db: Session = Depends(get_db)):
    """Resumen de cuenta (impagas) o historial completo del establecimiento."""
    from utils.pdf_generator import doc_detalle_deuda, _auto_path
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    sufijo = "completo" if completo else "impagas"
    path = _auto_path(f"deuda_{codigo.upper()}_{sufijo}_{ts}.pdf")
    if modo not in {"consolidada", "simple", "sin_interes"}:
        raise HTTPException(400, "Modo de mora desconocido")
    doc_detalle_deuda(db, path, codigo.upper(), solo_impagas=not completo,
                      modo_mora=modo)
    import os
    return FileResponse(path, media_type="application/pdf",
                        filename=os.path.basename(path),
                        content_disposition_type="inline")
