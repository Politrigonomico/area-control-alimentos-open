"""Emisión automática de deudas por período.

Motor único usado por las tres vías de generación:
  • el automatismo (arranque del servidor + chequeo diario) — main.py
  • el botón "Generar Deudas Masivas" del panel de períodos — routers/rubros_emision.py
  • el botón "Generar deuda faltante" de la cuenta corriente — routers/deudas.py

Todas las operaciones son idempotentes: si el establecimiento ya tiene una
boleta para ese año/período, se omite. Nunca se duplica una deuda.
"""
from calendar import monthrange
from datetime import datetime

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database.models import Deuda, Emision, EmisionAuto, Establecimiento

# Vencimiento por defecto de cada período (mes, día) — patrón histórico del área.
VENCIMIENTO_DEFAULT = {1: (6, 15), 2: (12, 15)}

# Mes a partir del cual cada período se considera "en curso" y se puede emitir.
MES_INICIO_PERIODO = {1: 1, 2: 7}


def periodo_int(valor) -> int:
    """Normaliza el período a entero. La tabla emision lo guarda como texto
    ('01', '1', '02', '2') mientras que deudas.periodo es INTEGER."""
    try:
        return int(str(valor).strip())
    except (TypeError, ValueError):
        return 0


# ── Período de alta ──────────────────────────────────────────────────────────
# Un comercio que abrió en 2026 no puede deber el período 2 de 2014. Antes de
# emitir se calcula desde qué período corresponde facturarle a cada local, y
# todo lo anterior a esa fecha queda fuera.

def clave_periodo(anio, periodo) -> int:
    """Clave ordenable de un período: 2026 P1 → 20261. Sirve para comparar."""
    return (anio or 0) * 10 + (periodo or 0)


def _periodo_de_fecha(fecha: datetime | None) -> int | None:
    """Un semestre por fecha: enero-junio → P1, julio-diciembre → P2."""
    if not fecha:
        return None
    return clave_periodo(fecha.year, 1 if fecha.month <= 6 else 2)


def mapa_primera_deuda(db: Session, codigos: list[str] | None = None) -> dict[str, int]:
    """Primer período facturado de cada establecimiento, en una sola consulta."""
    q = (db.query(Deuda.codigo_establecimiento,
                  func.min(Deuda.anio * 10 + Deuda.periodo))
         .filter(Deuda.anio.isnot(None), Deuda.periodo.isnot(None))
         .group_by(Deuda.codigo_establecimiento))
    if codigos:
        q = q.filter(Deuda.codigo_establecimiento.in_([c.upper() for c in codigos]))
    return {cod: int(clave) for cod, clave in q if cod and clave}


def periodo_alta(estab: Establecimiento, primera_deuda: int | None,
                 hoy: datetime | None = None) -> tuple[int, str]:
    """Desde qué período corresponde facturar a este establecimiento.
    Devuelve (clave_periodo, motivo). Se usa el dato más confiable disponible:

      1. su primera boleta registrada — es historial real de facturación;
      2. la fecha del certificado;
      3. el inicio de trámite del inscripto;
      4. si no hay ningún antecedente, el período en curso — nunca retroactivo.
    """
    if primera_deuda:
        return primera_deuda, "primera boleta registrada"
    clave = _periodo_de_fecha(estab.fecha_certificado)
    if clave:
        return clave, "fecha de certificado"
    inscripto = getattr(estab, "inscripto", None)
    clave = _periodo_de_fecha(getattr(inscripto, "fecha_inicio_tramite", None))
    if clave:
        return clave, "inicio de trámite"
    hoy = hoy or datetime.now()
    return (clave_periodo(hoy.year, 1 if hoy.month <= 6 else 2),
            "sin antecedentes: se factura desde el período en curso")


def etiqueta_clave(clave: int) -> str:
    """20261 → '1/2026'"""
    return f"{clave % 10}/{clave // 10}" if clave else "—"


def _sumar_meses(fecha: datetime, meses: int) -> datetime:
    mes = fecha.month - 1 + meses
    anio = fecha.year + mes // 12
    mes = mes % 12 + 1
    dia = min(fecha.day, monthrange(anio, mes)[1])
    return datetime(anio, mes, dia)


def asegurar_periodos(db: Session, anio: int) -> list[str]:
    """Crea los períodos 1 y 2 del año indicado si no existen.
    Devuelve los ids creados. No toca los períodos ya cargados a mano."""
    creados = []
    for periodo, (mes, dia) in VENCIMIENTO_DEFAULT.items():
        eid = f"{periodo}-{anio}"
        if db.query(Emision).get(eid):
            continue
        venc = datetime(anio, mes, dia)
        # Sugerencia inicial editable. Las fechas históricas de Access se
        # preservan desde EMISION y no se infieren con esta función.
        from utils.pdf_generator import fecha_mora
        db.add(Emision(
            id_emision=eid, periodo=str(periodo), anio=anio,
            vencimiento=venc,
            primer_mora=fecha_mora(venc, 1),
            segunda_mora=fecha_mora(venc, 2),
        ))
        creados.append(eid)
    if creados:
        try:
            db.commit()
        except IntegrityError:
            # Otro worker creó el mismo período en paralelo: no es un error.
            db.rollback()
            return []
    return creados


def generar_deudas_periodo(db: Session, emision: Emision,
                           codigos: list[str] | None = None,
                           forzar: bool = True,
                           commit: bool = True) -> dict:
    """Emite las boletas del período para los establecimientos activos,
    usando las tasas guardadas en cada local (monto + anexos 1/2/3).

    codigos: si se indica, se limita a esos establecimientos (generación
             puntual desde la cuenta corriente); si no, va a todos los activos.
    forzar:  replica CONS_GENERA de Access y considera todos los que tienen
             Baja=False. La carga puntual puede enviarlo en False para aplicar
             la protección adicional contra períodos anteriores al alta.
    """
    periodo = periodo_int(emision.periodo)
    clave_emision = clave_periodo(emision.anio, periodo)

    query = db.query(Establecimiento).filter_by(baja=False)
    if codigos:
        query = query.filter(
            Establecimiento.codigo_establecimiento.in_([c.upper() for c in codigos]))
    activos = query.all()

    # Una sola consulta para saber quién ya tiene boleta de este período.
    ya_emitidas = {
        cod for (cod,) in db.query(Deuda.codigo_establecimiento)
        .filter(Deuda.anio == emision.anio, Deuda.periodo == periodo)
    }
    primeras = mapa_primera_deuda(db, codigos)

    creadas, omitidas, previos_al_alta, importe_total = 0, 0, 0, 0.0
    for estab in activos:
        cod = estab.codigo_establecimiento
        if cod in ya_emitidas:
            omitidas += 1
            continue
        if not forzar:
            alta, _ = periodo_alta(estab, primeras.get(cod))
            if clave_emision < alta:
                # El local todavía no existía / no se le facturaba en ese período.
                previos_al_alta += 1
                continue
        importe = estab.monto_total
        db.add(Deuda(
            codigo_establecimiento=cod,
            anio=emision.anio, periodo=periodo,
            vencimiento=emision.vencimiento,
            importe=importe, pago=False, monto_abonado=0.0))
        creadas += 1
        importe_total += importe
    if commit:
        db.commit()
    return {"periodo": emision.id_emision, "creadas": creadas,
            "omitidas": omitidas, "previos_al_alta": previos_al_alta,
            "importe_total": round(importe_total, 2)}


def revertir_periodo(db: Session, emision: Emision) -> dict:
    """Deshace una emisión: borra las boletas IMPAGAS del período.
    Las que ya tienen pago registrado NO se tocan — para eliminarlas hay que
    revertir el pago primero, así nunca se pierde un cobro por accidente."""
    periodo = periodo_int(emision.periodo)
    base = db.query(Deuda).filter(Deuda.anio == emision.anio,
                                  Deuda.periodo == periodo)
    pagas = base.filter(Deuda.pago == True).count()
    eliminadas = base.filter(Deuda.pago == False).delete(synchronize_session=False)
    db.commit()
    return {"periodo": emision.id_emision, "eliminadas": eliminadas,
            "conservadas_pagas": pagas}


def periodo_en_curso(periodo: int, hoy: datetime) -> bool:
    """¿Ya arrancó el semestre de este período? (P1 desde enero, P2 desde julio)"""
    return hoy.month >= MES_INICIO_PERIODO.get(periodo, 1)


def ejecutar_automatico(db: Session, hoy: datetime | None = None) -> dict:
    """Rutina automática del año en curso: crea los períodos que falten y
    emite las boletas de los períodos cuyo semestre ya comenzó.

    Es segura de correr cuantas veces se quiera: si ya está todo emitido no
    hace nada. Solo actúa sobre el año actual, para no emitir retroactivo
    sin que alguien lo decida."""
    hoy = hoy or datetime.now()
    anio = hoy.year

    periodos_creados = asegurar_periodos(db, anio)
    detalle, creadas, ya_hechos = [], 0, []
    for periodo in (1, 2):
        if not periodo_en_curso(periodo, hoy):
            continue
        eid = f"{periodo}-{anio}"
        emision = db.query(Emision).get(eid)
        if not emision:
            continue

        # Candado: el primer worker que inserta la marca emite; el resto choca
        # contra la clave primaria y se retira sin tocar nada.
        marca = EmisionAuto(id_emision=eid, ejecutado=hoy, creadas=0)
        db.add(marca)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            ya_hechos.append(eid)
            continue

        # La emisión y la marca viajan en la misma transacción: si algo falla,
        # se deshacen las dos y el próximo intento vuelve a empezar limpio.
        try:
            r = generar_deudas_periodo(db, emision, commit=False)
            marca.creadas = r["creadas"]
            db.commit()
        except Exception:
            db.rollback()
            raise
        creadas += r["creadas"]
        detalle.append(r)

    return {"anio": anio, "periodos_creados": periodos_creados,
            "creadas": creadas, "detalle": detalle, "ya_emitidos": ya_hechos}
