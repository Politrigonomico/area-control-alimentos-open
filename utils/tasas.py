"""Reglas de tasas extraídas del flujo probado de Microsoft Access.

Access no calcula una tasa histórica desde el catálogo al emitir una deuda:
usa los cuatro importes guardados en ESTABLECIMIENTOS y suma los componentes.
La mora de CONS_deuda_consolidada usa DateDiff("m"), es decir, diferencia de
meses calendario, a razón del 3% mensual.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


TASA_MENSUAL_ACCESS = 3.0


@dataclass(frozen=True)
class ReglasMora:
    vigente_desde: datetime
    emision_primera_pct: float
    emision_segunda_pct: float
    deuda_simple_pct: float
    deuda_mensual_pct: float


REGLAS_ACCESS_INICIALES = ReglasMora(
    vigente_desde=datetime(2014, 1, 1),
    emision_primera_pct=3.0,
    emision_segunda_pct=6.0,
    deuda_simple_pct=3.0,
    deuda_mensual_pct=3.0,
)


def asegurar_configuracion_mora(session) -> None:
    """Crea la regla inicial extraída de Access cuando la tabla está vacía."""
    from database.models import ConfiguracionMora
    if session.query(ConfiguracionMora).count():
        return
    session.add(ConfiguracionMora(
        vigente_desde=REGLAS_ACCESS_INICIALES.vigente_desde,
        emision_primera_pct=REGLAS_ACCESS_INICIALES.emision_primera_pct,
        emision_segunda_pct=REGLAS_ACCESS_INICIALES.emision_segunda_pct,
        deuda_simple_pct=REGLAS_ACCESS_INICIALES.deuda_simple_pct,
        deuda_mensual_pct=REGLAS_ACCESS_INICIALES.deuda_mensual_pct,
    ))
    session.commit()


def obtener_reglas_mora(session, fecha: datetime | None = None) -> ReglasMora:
    """Obtiene la versión vigente en una fecha, con respaldo seguro inicial."""
    from database.models import ConfiguracionMora
    fecha = fecha or datetime.now()
    row = (session.query(ConfiguracionMora)
           .filter(ConfiguracionMora.vigente_desde <= fecha)
           .order_by(ConfiguracionMora.vigente_desde.desc())
           .first())
    if row is None:
        row = (session.query(ConfiguracionMora)
               .order_by(ConfiguracionMora.vigente_desde.asc()).first())
    if row is None:
        return REGLAS_ACCESS_INICIALES
    return ReglasMora(
        vigente_desde=row.vigente_desde,
        emision_primera_pct=float(row.emision_primera_pct),
        emision_segunda_pct=float(row.emision_segunda_pct),
        deuda_simple_pct=float(row.deuda_simple_pct),
        deuda_mensual_pct=float(row.deuda_mensual_pct),
    )


def importe_tasa_access(*montos: float | int | None) -> float:
    """Equivalente a ``[Monto]+[Monto1]+[Monto2]+[Monto3]`` de Access."""
    return sum(float(monto or 0.0) for monto in montos)


def meses_mora_access(vencimiento: datetime | None,
                      hoy: datetime | None = None) -> int:
    """Equivalente a Access ``DateDiff("m", vencimiento, Now())``.

    Se limita a cero para fechas futuras: las consultas de detalle de Access
    no aplican recargo antes del vencimiento y una deuda futura no debe tener
    interés negativo en la interfaz web.
    """
    if not vencimiento:
        return 0
    hoy = hoy or datetime.now()
    meses = (hoy.year - vencimiento.year) * 12 + hoy.month - vencimiento.month
    return max(0, meses)


def calcular_interes_access(importe: float | int | None,
                            vencimiento: datetime | None,
                            hoy: datetime | None = None,
                            porcentaje_mensual: float = TASA_MENSUAL_ACCESS
                            ) -> tuple[int, float, float]:
    """Devuelve meses, porcentaje acumulado e importe actualizado."""
    nominal = float(importe or 0.0)
    meses = meses_mora_access(vencimiento, hoy)
    porcentaje = meses * float(porcentaje_mensual)
    actualizado = nominal * (1.0 + porcentaje / 100.0)
    return meses, porcentaje, actualizado


def calcular_recargo_simple_access(importe: float | int | None,
                                   vencimiento: datetime | None,
                                   hoy: datetime | None = None,
                                   porcentaje: float = TASA_MENSUAL_ACCESS
                                   ) -> tuple[float, float]:
    """CONS_deudas: aplica un único recargo si la deuda ya venció."""
    nominal = float(importe or 0.0)
    hoy = hoy or datetime.now()
    vencida = bool(vencimiento and vencimiento.date() < hoy.date())
    recargo = nominal * float(porcentaje) / 100.0 if vencida else 0.0
    return recargo, nominal + recargo


def importes_mora_emision_access(importe: float | int | None,
                                 reglas: ReglasMora
                                 ) -> tuple[float, float, float]:
    """LIQUIDACIÓN_TASA: base, primera mora y segunda mora."""
    nominal = float(importe or 0.0)
    return (
        nominal,
        nominal * (1.0 + reglas.emision_primera_pct / 100.0),
        nominal * (1.0 + reglas.emision_segunda_pct / 100.0),
    )
