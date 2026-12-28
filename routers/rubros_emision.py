"""Rubros, Anexos y Períodos de Emisión — espejo de ui/rubros_emision.py.
Incluye actualización masiva por porcentaje y generación masiva de deudas.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import (Rubro, Anexo1, Anexo2, Anexo3, Emision,
                             Establecimiento, Deuda, ConfiguracionMora)
from utils.deps import get_current_user
from utils.helpers import parse_date_str, format_date, iso_date
from utils.emision_auto import (generar_deudas_periodo, revertir_periodo,
                                periodo_int)

router = APIRouter(prefix="/api/rubros", tags=["rubros"],
                   dependencies=[Depends(get_current_user)])

TABLAS = {"rubros": Rubro, "anexo1": Anexo1, "anexo2": Anexo2, "anexo3": Anexo3}


def _tabla(nombre: str):
    model = TABLAS.get(nombre)
    if not model:
        raise HTTPException(404, f"Tabla desconocida: {nombre}")
    return model


@router.get("/tabla/{tabla}")
def listar(tabla: str, db: Session = Depends(get_db)):
    model = _tabla(tabla)
    rows = db.query(model).order_by(model.id_rubro).all()
    return [{"id": r.id_rubro, "nombre": r.nombre or "", "valor": r.valor or 0.0}
            for r in rows]


class RubroIn(BaseModel):
    nombre: str
    valor: float = 0.0


@router.post("/tabla/{tabla}")
def crear(tabla: str, data: RubroIn, db: Session = Depends(get_db)):
    model = _tabla(tabla)
    if not data.nombre.strip():
        raise HTTPException(400, "El nombre es obligatorio")
    obj = model(nombre=data.nombre.strip().upper(), valor=data.valor)
    db.add(obj)
    db.commit()
    return {"ok": True, "id": obj.id_rubro}


@router.put("/tabla/{tabla}/{rid}")
def actualizar(tabla: str, rid: int, data: RubroIn, db: Session = Depends(get_db)):
    model = _tabla(tabla)
    obj = db.query(model).get(rid)
    if not obj:
        raise HTTPException(404, "Rubro no encontrado")
    obj.nombre = data.nombre.strip().upper()
    obj.valor = data.valor
    db.commit()
    return {"ok": True}


@router.delete("/tabla/{tabla}/{rid}")
def eliminar(tabla: str, rid: int, db: Session = Depends(get_db)):
    model = _tabla(tabla)
    obj = db.query(model).get(rid)
    if not obj:
        raise HTTPException(404, "Rubro no encontrado")
    db.delete(obj)
    db.commit()
    return {"ok": True}


@router.post("/tabla/{tabla}/copiar-de-principal")
def copiar_de_principal(tabla: str, db: Session = Depends(get_db)):
    """Copia los rubros principales dentro de un anexo (anexo1/2/3),
    conservando el mismo id_rubro. No duplica los que ya existen."""
    if tabla == "rubros":
        raise HTTPException(400, "Esta acción solo aplica a los anexos.")
    model = _tabla(tabla)
    existentes = {r.id_rubro for r in db.query(model.id_rubro).all()}
    copiados = 0
    for r in db.query(Rubro).all():
        if r.id_rubro in existentes:
            continue
        db.add(model(id_rubro=r.id_rubro, nombre=r.nombre, valor=r.valor))
        copiados += 1
    db.commit()
    return {"ok": True, "copiados": copiados}


@router.delete("/tabla/{tabla}/vaciar")
def vaciar_anexo(tabla: str, db: Session = Depends(get_db)):
    """Borra todos los registros de un anexo (anexo1/2/3)."""
    if tabla == "rubros":
        raise HTTPException(400, "No se puede vaciar la tabla de rubros principales.")
    model = _tabla(tabla)
    borrados = db.query(model).delete()
    db.commit()
    return {"ok": True, "borrados": borrados}


class PorcentajeIn(BaseModel):
    porcentaje: float


# Campo de Establecimiento que corresponde a cada tabla de referencia.
CAMPOS_ESTABLECIMIENTO = {
    Rubro:  ("rubro_id",  "monto"),
    Anexo1: ("anexo1_id", "monto1"),
    Anexo2: ("anexo2_id", "monto2"),
    Anexo3: ("anexo3_id", "monto3"),
}


def propagar_a_establecimientos(db: Session, modelos: list, aplicar: bool = True) -> dict:
    """Deja la tasa de cada establecimiento igual al valor vigente de su
    rubro/anexo.

    Solo toca la ficha del establecimiento. Las deudas **ya emitidas conservan
    el importe con el que salieron**: lo viejo no se refactura. El valor nuevo
    rige a partir de la próxima emisión.

    Con aplicar=False no escribe nada y sirve de vista previa.
    """
    # Access actualiza la tabla completa, no solo los activos.
    activos = db.query(Establecimiento).all()
    cambios, delta = {}, 0.0
    for m in modelos:
        campo_id, campo_monto = CAMPOS_ESTABLECIMIENTO[m]
        valores = {r.id_rubro: (r.valor or 0.0) for r in db.query(m).all()}
        for e in activos:
            ref = getattr(e, campo_id)
            if not ref or ref not in valores:
                continue
            nuevo, actual = valores[ref], getattr(e, campo_monto) or 0.0
            if abs(actual - nuevo) < 0.01:
                continue
            if aplicar:
                setattr(e, campo_monto, nuevo)
            cambios[e.codigo_establecimiento] = True
            delta += nuevo - actual
    return {"establecimientos_actualizados": len(cambios),
            "diferencia_por_periodo": round(delta, 2)}


def realinear_deudas_impagas(db: Session, anio: int | None = None,
                             aplicar: bool = True) -> dict:
    """Lleva las boletas IMPAGAS del año indicado a la tasa vigente del local,
    para que un aumento aplicado hoy corra sobre la deuda que todavía no se cobró.

    Deliberadamente NO toca:
      • las boletas ya cobradas — reajustarlas le reabriría deuda a quien pagó
        en término;
      • los años anteriores — lo viejo se cobra con su importe original y con
        los intereses calculados sobre ese importe;
      • las boletas sin código de establecimiento (registros a depurar).
    """
    anio = anio or datetime.now().year
    montos = {e.codigo_establecimiento: e.monto_total
              for e in db.query(Establecimiento).filter_by(baja=False)}
    tocadas, delta = 0, 0.0
    for d in db.query(Deuda).filter(Deuda.anio == anio, Deuda.pago == False):
        cod = (d.codigo_establecimiento or "").strip()
        if cod not in montos:
            continue
        nuevo, actual = montos[cod], d.importe or 0.0
        if abs(nuevo - actual) < 0.01:
            continue
        if aplicar:
            d.importe = nuevo
        tocadas += 1
        delta += nuevo - actual
    return {"deudas_reajustadas": tocadas, "diferencia_deudas": round(delta, 2)}


@router.get("/tabla/{tabla}/preview-porcentaje")
def preview_porcentaje(tabla: str, pct: float, db: Session = Depends(get_db)):
    model = _tabla(tabla)
    factor = 1 + pct / 100
    rows = db.query(model).order_by(model.nombre).all()
    return [{"nombre": r.nombre or "", "valor_actual": r.valor or 0.0,
             "valor_nuevo": round((r.valor or 0.0) * factor, 2)} for r in rows]


@router.post("/tabla/{tabla}/aplicar-porcentaje")
def aplicar_porcentaje(tabla: str, data: PorcentajeIn, db: Session = Depends(get_db)):
    """Actualiza valores de referencia. Si la tabla es 'rubros' también
    actualiza los tres anexos (igual que el escritorio).

    La tasa de los establecimientos **sigue al rubro** en la misma operación,
    como en las consultas de actualización de Access. Las deudas ya emitidas
    no se reajustan: conservan el importe histórico con el que salieron.
    """
    model = _tabla(tabla)
    factor = 1 + data.porcentaje / 100
    actualizados = 0
    modelos = [model] + ([Anexo1, Anexo2, Anexo3] if model is Rubro else [])
    for m in modelos:
        for r in db.query(m).all():
            if r.valor and r.valor > 0:
                # Access persiste el resultado Double sin redondearlo antes de
                # usarlo en la próxima emisión.
                r.valor = r.valor * factor
                if m is model:
                    actualizados += 1
    db.flush()          # los montos nuevos tienen que estar visibles al propagar
    propagado = propagar_a_establecimientos(db, modelos)
    db.flush()
    db.commit()
    return {"ok": True, "actualizados": actualizados,
            "anexos_incluidos": model is Rubro, **propagado,
            # Access no reescribe DEUDAS al actualizar los valores de rubro.
            "deudas_reajustadas": 0, "diferencia_deudas": 0.0}


# ── Períodos de Emisión ──────────────────────────────────────────────────────

@router.get("/reglas-mora")
def listar_reglas_mora(db: Session = Depends(get_db)):
    from utils.tasas import asegurar_configuracion_mora
    asegurar_configuracion_mora(db)
    rows = (db.query(ConfiguracionMora)
            .order_by(ConfiguracionMora.vigente_desde.desc()).all())
    return [{
        "id": r.id,
        "vigente_desde": iso_date(r.vigente_desde),
        "emision_primera_pct": r.emision_primera_pct,
        "emision_segunda_pct": r.emision_segunda_pct,
        "deuda_simple_pct": r.deuda_simple_pct,
        "deuda_mensual_pct": r.deuda_mensual_pct,
    } for r in rows]


class ReglaMoraIn(BaseModel):
    vigente_desde: str
    emision_primera_pct: float
    emision_segunda_pct: float
    deuda_simple_pct: float
    deuda_mensual_pct: float


@router.post("/reglas-mora")
def crear_regla_mora(data: ReglaMoraIn, db: Session = Depends(get_db)):
    vigencia = parse_date_str(data.vigente_desde)
    if not vigencia:
        raise HTTPException(400, "La fecha de vigencia es obligatoria")
    porcentajes = (
        data.emision_primera_pct, data.emision_segunda_pct,
        data.deuda_simple_pct, data.deuda_mensual_pct,
    )
    if any(p < 0 or p > 100 for p in porcentajes):
        raise HTTPException(400, "Los porcentajes deben estar entre 0 y 100")
    if data.emision_segunda_pct < data.emision_primera_pct:
        raise HTTPException(400, "La segunda mora no puede ser menor que la primera")
    if db.query(ConfiguracionMora).filter_by(vigente_desde=vigencia).first():
        raise HTTPException(400, "Ya existe una configuración para esa fecha")
    row = ConfiguracionMora(
        vigente_desde=vigencia,
        emision_primera_pct=data.emision_primera_pct,
        emision_segunda_pct=data.emision_segunda_pct,
        deuda_simple_pct=data.deuda_simple_pct,
        deuda_mensual_pct=data.deuda_mensual_pct,
    )
    db.add(row)
    db.commit()
    return {"ok": True, "id": row.id}


@router.get("/emision")
def listar_emision(db: Session = Depends(get_db)):
    rows = db.query(Emision).order_by(Emision.anio.desc(), Emision.periodo.desc()).all()
    return [{
        "id": e.id_emision, "periodo": e.periodo, "anio": e.anio,
        "vencimiento": format_date(e.vencimiento),
        "vencimiento_iso": iso_date(e.vencimiento),
        "primer_mora": format_date(e.primer_mora),
        "primer_mora_iso": iso_date(e.primer_mora),
        "segunda_mora": format_date(e.segunda_mora),
        "segunda_mora_iso": iso_date(e.segunda_mora),
    } for e in rows]


class EmisionIn(BaseModel):
    periodo: int
    anio: int
    vencimiento: str = ""
    primer_mora: str = ""
    segunda_mora: str = ""


@router.post("/emision")
def crear_emision(data: EmisionIn, db: Session = Depends(get_db)):
    eid = f"{data.periodo}-{data.anio}"
    if db.query(Emision).get(eid):
        raise HTTPException(400, f"El período '{eid}' ya existe")
    em = Emision(id_emision=eid, periodo=data.periodo, anio=data.anio,
                 vencimiento=parse_date_str(data.vencimiento),
                 primer_mora=parse_date_str(data.primer_mora),
                 segunda_mora=parse_date_str(data.segunda_mora))
    db.add(em)
    db.commit()
    return {"ok": True, "id": eid}


@router.put("/emision/{eid}")
def actualizar_emision(eid: str, data: EmisionIn, db: Session = Depends(get_db)):
    em = db.query(Emision).get(eid)
    if not em:
        raise HTTPException(404, "Período no encontrado")
    em.vencimiento = parse_date_str(data.vencimiento)
    em.primer_mora = parse_date_str(data.primer_mora)
    em.segunda_mora = parse_date_str(data.segunda_mora)
    db.commit()
    return {"ok": True}


@router.delete("/emision/{eid}")
def eliminar_emision(eid: str, db: Session = Depends(get_db)):
    em = db.query(Emision).get(eid)
    if not em:
        raise HTTPException(404, "Período no encontrado")
    db.delete(em)
    db.commit()
    return {"ok": True}


@router.post("/emision/{eid}/generar-deudas")
def generar_deudas_masivas(eid: str, db: Session = Depends(get_db)):
    """Genera boletas para todos los comercios activos usando sus tasas
    históricas. Omite los que ya tienen deuda para el período.
    Es la misma rutina que corre el automatismo diario."""
    emision = db.query(Emision).get(eid)
    if not emision:
        raise HTTPException(404, "Período no encontrado")
    r = generar_deudas_periodo(db, emision)
    return {"ok": True, **r}


@router.post("/emision/{eid}/revertir-deudas")
def revertir_deudas_masivas(eid: str, db: Session = Depends(get_db)):
    """Deshace la emisión de un período: elimina sus boletas IMPAGAS.
    Las que ya fueron cobradas se conservan (hay que revertir el pago primero)."""
    emision = db.query(Emision).get(eid)
    if not emision:
        raise HTTPException(404, "Período no encontrado")
    r = revertir_periodo(db, emision)
    return {"ok": True, **r}


@router.get("/emision/{eid}/estado")
def estado_emision(eid: str, db: Session = Depends(get_db)):
    """Cuántas boletas tiene emitidas el período y cuántos activos faltan."""
    emision = db.query(Emision).get(eid)
    if not emision:
        raise HTTPException(404, "Período no encontrado")
    periodo = periodo_int(emision.periodo)
    emitidas = db.query(Deuda).filter(Deuda.anio == emision.anio,
                                      Deuda.periodo == periodo).count()
    pagas = db.query(Deuda).filter(Deuda.anio == emision.anio,
                                   Deuda.periodo == periodo,
                                   Deuda.pago == True).count()
    # LIQUIDACIÓN_TASA de Access imprime desde ESTABLECIMIENTOS y toma el
    # arancel vigente; la existencia de una fila en DEUDAS no condiciona el PDF.
    imprimibles = (db.query(Establecimiento)
                   .filter(func.trim(Establecimiento.codigo_establecimiento) != "",
                           Establecimiento.estado_tramite != "BAJA")
                   .count())
    activos = db.query(Establecimiento).filter_by(baja=False).count()
    return {"periodo": eid, "emitidas": emitidas, "pagas": pagas,
            "imprimibles": imprimibles, "activos": activos,
            "faltantes": max(activos - emitidas, 0)}


@router.get("/emision/{eid}/boletas.pdf")
def imprimir_boletas_emision(eid: str, db: Session = Depends(get_db)):
    """PDF de liquidación usando los importes vigentes, como Access."""
    emision = db.query(Emision).get(eid)
    if not emision:
        raise HTTPException(404, "Período no encontrado")
    periodo = periodo_int(emision.periodo)
    if not (db.query(Establecimiento)
            .filter(func.trim(Establecimiento.codigo_establecimiento) != "",
                    Establecimiento.estado_tramite != "BAJA")
            .count()):
        raise HTTPException(400, "No hay establecimientos habilitados para liquidar")

    from utils.pdf_generator import _auto_path, doc_boletas_tasa_emision
    path = _auto_path(f"boletas_tasa_{eid}_{datetime.now():%Y%m%d_%H%M%S}.pdf")
    doc_boletas_tasa_emision(db, path, periodo, emision.anio)

    import os
    return FileResponse(path, media_type="application/pdf",
                        filename=os.path.basename(path),
                        content_disposition_type="inline")
