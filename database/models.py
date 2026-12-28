"""
Modelos SQLAlchemy - Sistema Área de Alimentos Fighiera (versión Web)
Reutilizados del sistema de escritorio + modelos nuevos para la web
(Usuario para autenticación y Documento para el portal del comerciante).
"""
from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Float, Boolean, DateTime, Text, ForeignKey,
    UniqueConstraint
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


class Rubro(Base):
    __tablename__ = "rubros"

    id_rubro    = Column(Integer, primary_key=True)
    nombre      = Column(String(255), nullable=False)
    valor       = Column(Float, default=0.0)

    establecimientos = relationship("Establecimiento", back_populates="rubro_rel",
                                    foreign_keys="Establecimiento.rubro_id")

    def __repr__(self):
        return f"<Rubro {self.id_rubro}: {self.nombre}>"


class Anexo1(Base):
    __tablename__ = "anexo1"
    id_rubro = Column(Integer, primary_key=True)
    nombre   = Column(String(255))
    valor    = Column(Float, default=0.0)


class Anexo2(Base):
    __tablename__ = "anexo2"
    id_rubro = Column(Integer, primary_key=True)
    nombre   = Column(String(255))
    valor    = Column(Float, default=0.0)


class Anexo3(Base):
    __tablename__ = "anexo3"
    id_rubro = Column(Integer, primary_key=True)
    nombre   = Column(String(255))
    valor    = Column(Float, default=0.0)


class Inscripto(Base):
    __tablename__ = "inscriptos"

    codigo_inscripcion         = Column(Integer, primary_key=True)
    apellido_razonsocial       = Column(String(200))
    nombres                    = Column(String(255))
    tipo_documento             = Column(String(6))
    numero_documento           = Column(String(8))
    tipo_identificacion        = Column(String(5))
    numero_identificacion      = Column(String(11))
    domicilio                  = Column(String(255))
    numero_domicilio           = Column(String(50))
    localidad                  = Column(String(255))
    codigo_postal              = Column(String(4))
    provincia                  = Column(String(255))
    telefono                   = Column(String(14))
    telefono_movil             = Column(String(18))
    correo                     = Column(String(255))
    observaciones              = Column(Text)
    monto_sellado              = Column(Float, default=0.0)
    fecha_inicio_tramite       = Column(DateTime, nullable=True)

    establecimientos = relationship("Establecimiento", back_populates="inscripto")

    @property
    def nombre_completo(self):
        apellido = (self.apellido_razonsocial or "").strip().title()
        nombres  = (self.nombres or "").strip().title()
        if nombres:
            return f"{apellido}, {nombres}"
        return apellido


class Establecimiento(Base):
    __tablename__ = "establecimientos"

    codigo_establecimiento     = Column(String(6), primary_key=True)
    codigo_inscripcion         = Column(Integer, ForeignKey("inscriptos.codigo_inscripcion"), nullable=True)
    nombre_establecimiento     = Column(String(255))
    domicilio_establecimiento  = Column(String(150))
    numero_establecimiento     = Column(String(50))
    localidad_establecimiento  = Column(String(50))
    codigo_postal              = Column(Integer, nullable=True)
    provincia_establecimiento  = Column(String(50))
    telefono_establecimiento   = Column(String(14))
    rubro_id                   = Column(Integer, ForeignKey("rubros.id_rubro"), nullable=True)
    monto                      = Column(Float, default=0.0)
    anexo1_id                  = Column(Integer, nullable=True)
    monto1                     = Column(Float, default=0.0)
    anexo2_id                  = Column(Integer, nullable=True)
    monto2                     = Column(Float, default=0.0)
    anexo3_id                  = Column(Integer, nullable=True)
    monto3                     = Column(Float, default=0.0)
    estado_tramite             = Column(String(25))
    fecha_certificado          = Column(DateTime, nullable=True)
    acta_emplazamiento         = Column(Integer, nullable=True)
    acta_infraccion            = Column(Integer, nullable=True)
    solicitudes                = Column(String(100))
    observaciones              = Column(Text)
    acta_multinfuncion         = Column(Integer, nullable=True)
    planilla_descargo          = Column(DateTime, nullable=True)
    baja                       = Column(Boolean, default=False)

    inscripto    = relationship("Inscripto", back_populates="establecimientos")
    rubro_rel    = relationship("Rubro", back_populates="establecimientos",
                                foreign_keys=[rubro_id])
    deudas       = relationship("Deuda", back_populates="establecimiento",
                                cascade="all, delete-orphan")
    auditorias   = relationship("Auditoria", back_populates="establecimiento",
                                cascade="all, delete-orphan")
    sanidad_list = relationship("Sanidad", back_populates="establecimiento",
                                cascade="all, delete-orphan")
    documentos   = relationship("Documento", back_populates="establecimiento",
                                cascade="all, delete-orphan")
    solicitudes_baja = relationship("SolicitudBaja", back_populates="establecimiento",
                                    cascade="all, delete-orphan",
                                    order_by="SolicitudBaja.fecha_solicitud")

    @property
    def monto_total(self):
        # Regla de emisión de Access: Monto + Monto1 + Monto2 + Monto3.
        from utils.tasas import importe_tasa_access
        return importe_tasa_access(self.monto, self.monto1, self.monto2, self.monto3)


class Emision(Base):
    __tablename__ = "emision"

    id_emision  = Column(String(10), primary_key=True)
    periodo     = Column(String(2))
    anio        = Column(Integer)
    vencimiento = Column(DateTime, nullable=True)
    primer_mora = Column(DateTime, nullable=True)
    segunda_mora= Column(DateTime, nullable=True)

    def __repr__(self):
        return f"<Emision {self.id_emision}>"


class ConfiguracionMora(Base):
    """Reglas de mora versionadas por fecha de vigencia.

    Access guardaba estos porcentajes dentro de consultas. En la plataforma
    web son datos auditables para que un cambio futuro no obligue a modificar
    código ni altere silenciosamente las reglas de períodos anteriores.
    """
    __tablename__ = "configuracion_mora"
    __table_args__ = (UniqueConstraint("vigente_desde", name="uq_mora_vigencia"),)

    id                    = Column(Integer, primary_key=True)
    vigente_desde         = Column(DateTime, nullable=False)
    emision_primera_pct   = Column(Float, nullable=False, default=3.0)
    emision_segunda_pct   = Column(Float, nullable=False, default=6.0)
    deuda_simple_pct      = Column(Float, nullable=False, default=3.0)
    deuda_mensual_pct     = Column(Float, nullable=False, default=3.0)
    creado                = Column(DateTime, default=datetime.now, nullable=False)


class EmisionAuto(Base):
    """Marca de emisión automática ya ejecutada para un período.

    El servicio corre con varios workers de gunicorn y cada uno ejecuta su
    propio arranque. Esta tabla es el candado: el primer worker que logra
    insertar la marca es el único que emite; los demás chocan contra la clave
    primaria y se retiran. También evita que el automatismo vuelva a crear
    boletas que el operador borró a propósito.
    """
    __tablename__ = "emision_auto"

    id_emision = Column(String(10), primary_key=True)   # "1-2026"
    ejecutado  = Column(DateTime, default=datetime.now)
    creadas    = Column(Integer, default=0)


class Deuda(Base):
    __tablename__ = "deudas"

    codigo_deuda            = Column(Integer, primary_key=True)
    codigo_establecimiento  = Column(String(6), ForeignKey("establecimientos.codigo_establecimiento"))
    periodo                 = Column(Integer)
    anio                    = Column(Integer)
    vencimiento             = Column(DateTime, nullable=True)
    importe                 = Column(Float, default=0.0)
    pago                    = Column(Boolean, default=False)
    fecha_pago              = Column(DateTime, nullable=True)
    monto_abonado           = Column(Float, default=0.0)
    medio_pago              = Column(String(20), nullable=True)  # EFECTIVO / TRANSFERENCIA

    establecimiento = relationship("Establecimiento", back_populates="deudas")

    @property
    def saldo(self):
        if self.pago:
            return 0.0
        return (self.importe or 0.0) - (self.monto_abonado or 0.0)


class Auditoria(Base):
    __tablename__ = "auditorias"

    codigo_auditoria        = Column(Integer, primary_key=True)
    codigo_establecimiento  = Column(String(6), ForeignKey("establecimientos.codigo_establecimiento"),
                                    nullable=True)
    numero_auditoria        = Column(Float, nullable=True)
    fecha_auditoria         = Column(DateTime, nullable=True)
    alcances                = Column(String(255))
    conformidades           = Column(String(255))
    acta_multinfuncion      = Column(String(255))
    no_conformidades        = Column(Text)
    detalle_anexo           = Column(Text)
    conclusiones            = Column(Text)
    material_adjunto        = Column(Text)
    anexo_auditoria_num     = Column(Text)

    establecimiento = relationship("Establecimiento", back_populates="auditorias")


class Sanidad(Base):
    __tablename__ = "sanidad"

    codigo_sanidad              = Column(Integer, primary_key=True)
    codigo_establecimiento      = Column(String(6), ForeignKey("establecimientos.codigo_establecimiento"))
    libreta_sanitaria           = Column(Boolean, default=False)
    apellido_titular            = Column(String(50))
    nombre_titular              = Column(String(100))
    venc_libreta_titular        = Column(DateTime, nullable=True)
    apellido_empleado1          = Column(String(50))
    nombre_empleado1            = Column(String(255))
    venc_libreta_empleado1      = Column(DateTime, nullable=True)
    apellido_empleado2          = Column(String(50))
    nombre_empleado2            = Column(String(255))
    venc_libreta_empleado2      = Column(DateTime, nullable=True)
    carnet_manipulador          = Column(Boolean, default=False)
    certificado_manipulador     = Column(Boolean, default=False)
    fecha_certificado_manip     = Column(DateTime, nullable=True)
    inscripto_curso_bpm         = Column(Boolean, default=False)

    establecimiento = relationship("Establecimiento", back_populates="sanidad_list")


# ── Modelos nuevos exclusivos de la plataforma web ───────────────────────────

class Usuario(Base):
    """Usuarios del sistema web (operadores administrativos)."""
    __tablename__ = "usuarios"

    id            = Column(Integer, primary_key=True)
    username      = Column(String(50), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    nombre        = Column(String(120))
    rol           = Column(String(20), default="operador")  # admin / operador
    activo        = Column(Boolean, default=True)
    creado        = Column(DateTime, default=datetime.now)


class Documento(Base):
    """PDFs subidos por los comerciantes desde el portal público."""
    __tablename__ = "documentos"

    id                     = Column(Integer, primary_key=True)
    codigo_establecimiento = Column(String(6), ForeignKey("establecimientos.codigo_establecimiento"))
    nombre_archivo         = Column(String(255))
    ruta_archivo           = Column(String(500))
    descripcion            = Column(String(255))
    fecha_subida           = Column(DateTime, default=datetime.now)
    revisado               = Column(Boolean, default=False)

    establecimiento = relationship("Establecimiento", back_populates="documentos")


class SolicitudBaja(Base):
    """Pedido de baja de un negocio completo o de uno de sus rubros.

    Sigue el circuito real del área, que tiene una visita en el medio:

    1. Se crea la solicitud indicando qué se da de baja. Queda ``EN ESPERA``.
    2. Se va al negocio con la solicitud impresa y un acta multifunción en
       papel, que se llena a mano.
    3. Al volver se escanea el acta, se carga acá y se resuelve si la baja
       procede (``BAJA``) o no (``RECHAZADA``).

    Mientras está en espera **no cambia nada** en la ficha: el rubro se sigue
    facturando, porque la solicitud sola no da de baja. La fecha que vale como
    fecha de baja es la del acta, no la del día que se carga en el sistema.

    Se guarda una copia del nombre y del monto que tenía el rubro para que el
    certificado se pueda reimprimir años después aunque cambie el catálogo.
    """
    __tablename__ = "solicitudes_baja"

    EN_ESPERA, BAJA, RECHAZADA = "EN ESPERA", "BAJA", "RECHAZADA"

    id                     = Column(Integer, primary_key=True)
    codigo_establecimiento = Column(String(6), ForeignKey("establecimientos.codigo_establecimiento"),
                                    index=True)
    # negocio | rubro | anexo1 | anexo2 | anexo3
    alcance                = Column(String(10))
    rubro_id               = Column(Integer, nullable=True)
    rubro_nombre           = Column(String(255))  # copia al pedir la baja
    monto                  = Column(Float, default=0.0)
    estado                 = Column(String(12), default=EN_ESPERA, index=True)
    fecha_solicitud        = Column(DateTime, default=datetime.now)
    motivo                 = Column(String(255), nullable=True)
    usuario_solicitud      = Column(String(50), nullable=True)

    # Resolución: lo que trae el acta multifunción escaneada.
    acta_numero            = Column(String(50), nullable=True)
    acta_fecha             = Column(DateTime, nullable=True)   # fecha de baja
    acta_archivo           = Column(String(500), nullable=True)
    resuelto_en            = Column(DateTime, nullable=True)
    resolucion_obs         = Column(String(255), nullable=True)
    usuario_resolucion     = Column(String(50), nullable=True)

    establecimiento = relationship("Establecimiento", back_populates="solicitudes_baja")

    @property
    def es_negocio(self):
        return self.alcance == "negocio"

    @property
    def fecha_baja(self):
        """Fecha con la que se certifica la baja: la del acta."""
        return self.acta_fecha or self.resuelto_en
