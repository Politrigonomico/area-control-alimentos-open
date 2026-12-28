"""
Documentos institucionales PDF — Área de Alimentos, Comuna de Fighiera
Replica exacta de los formularios originales del sistema viejo.

Documentos:
  1. Acta de Auditoría
  2. Recibo de Pago de Inicio de Trámite
  3. Recibo de Tasa de Inscripción Área de Alimentos
  4. Detalle de Deuda / Recibo con intereses
  5. Certificado de Inscripción
"""
from calendar import monthrange
from datetime import datetime, timedelta
import locale

# Intentar configurar locale español; si falla usar mapeo manual
_DIAS_ES   = ["lunes","martes","miércoles","jueves","viernes","sábado","domingo"]
_MESES_ES  = ["enero","febrero","marzo","abril","mayo","junio",
               "julio","agosto","septiembre","octubre","noviembre","diciembre"]

def _fecha_larga_es(dt=None):
    if dt is None:
        dt = datetime.now()
    dia_nombre = _DIAS_ES[dt.weekday()]
    mes_nombre = _MESES_ES[dt.month - 1]
    return f"{dia_nombre}, {dt.day} de {mes_nombre} de {dt.year}"

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import cm, mm
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, KeepTogether, PageBreak,
)
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.lib.utils import ImageReader

# ── Constantes institucionales ───────────────────────────────────────────────
INSTITUCION   = "Comuna de Fighiera"
AREA          = "Área de Alimentos"
DIRECCION     = "San Martín 1075  -  Fighiera  -  2126  -  Santa Fe"
TELEFONO      = "Teléfono: 3402533508"
EMAIL         = "e-mail: assalfighiera@yahoo.com.ar"

# Logo institucional
import os as _os_logo
LOGO_PATH = _os_logo.path.join(_os_logo.path.dirname(_os_logo.path.abspath(__file__)), "logo_comuna.png")

# Carpeta donde se guardan todos los PDFs generados automáticamente en el directorio del sistema del usuario
import os as _os
from database.connection import DB_DIR as _WEB_DIR
PDF_DIR = _os.path.join(_WEB_DIR, "pdfs_generados")
_os.makedirs(PDF_DIR, exist_ok=True)

def limpiar_pdfs_antiguos(dias_retencion=7):
    """Elimina automáticamente PDFs de la carpeta que sean más antiguos que los días de retención."""
    try:
        import time
        ahora = time.time()
        limite = ahora - (dias_retencion * 24 * 3600)
        if _os.path.exists(PDF_DIR):
            for archivo in _os.listdir(PDF_DIR):
                if archivo.endswith(".pdf"):
                    ruta = _os.path.join(PDF_DIR, archivo)
                    try:
                        if _os.path.getmtime(ruta) < limite:
                            _os.remove(ruta)
                    except Exception:
                        pass
    except Exception:
        pass

def _auto_path(nombre_archivo: str) -> str:
    """Genera ruta automática dentro de pdfs_generados/ y limpia los antiguos."""
    _os.makedirs(PDF_DIR, exist_ok=True)
    limpiar_pdfs_antiguos(dias_retencion=7)
    return _os.path.join(PDF_DIR, nombre_archivo)

def abrir_pdf(path: str):
    """Abre el PDF con el visor del sistema sin diálogo de guardado."""
    import subprocess, sys
    if sys.platform.startswith("win"):
        _os.startfile(path)
    elif sys.platform.startswith("darwin"):
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])

# ── Colores ──────────────────────────────────────────────────────────────────
AZUL      = colors.HexColor("#1a3a5c")
AZUL_CLARO= colors.HexColor("#dce8f5")
NEGRO     = colors.black
GRIS      = colors.HexColor("#555555")
GRIS_FILA = colors.HexColor("#f2f2f2")


# ── Helpers ──────────────────────────────────────────────────────────────────

def _fmt_fecha(dt):
    if not dt:
        return ""
    return dt.strftime("%d/%m/%Y")

def _fmt_moneda(v):
    if v is None:
        return "$ 0,00"
    return f"$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

def _sumar_meses(fecha: datetime, meses: int) -> datetime:
    mes = fecha.month - 1 + meses
    anio = fecha.year + mes // 12
    mes = mes % 12 + 1
    return fecha.replace(year=anio, month=mes,
                         day=min(fecha.day, monthrange(anio, mes)[1]))


def _proximo_habil(fecha: datetime) -> datetime:
    """Sábado o domingo corren al lunes siguiente."""
    while fecha.weekday() >= 5:
        fecha += timedelta(days=1)
    return fecha


def fecha_mora(vencimiento: datetime, n: int) -> datetime:
    """Sugerencia para una nueva emisión; no recalcula períodos históricos.

    Access guarda las tres fechas en EMISION y sus fechas históricas no siguen
    una única regla automática. La fecha persistida siempre tiene prioridad.
    """
    return _proximo_habil(_sumar_meses(vencimiento, n))


def _meses_mora(vencimiento: datetime) -> int:
    """Moras cumplidas según Access: DateDiff("m", vencimiento, Now())."""
    from utils.tasas import meses_mora_access
    return meses_mora_access(vencimiento)

def _calcular_interes(importe: float, vencimiento: datetime,
                      porcentaje_mensual: float = 3.0):
    """Calcula intereses con la misma regla mensual de Access."""
    from utils.tasas import calcular_interes_access
    return calcular_interes_access(
        importe, vencimiento, porcentaje_mensual=porcentaje_mensual)

def _cabecera_institucional(story, titulo: str, styles):
    """Bloque de encabezado común a todos los documentos — con logo."""
    from reportlab.platypus import Image as RLImage

    col_izq = []

    if _os_logo.path.exists(LOGO_PATH):
        logo_h = 1.4 * cm
        logo_w = logo_h * (212 / 238)
        logo_img = RLImage(LOGO_PATH, width=logo_w, height=logo_h)
        inst_txt = Paragraph(
            f"<b>{INSTITUCION}</b><br/>"
            f"<font size='10'>{AREA}</font><br/>"
            f"<font size='8'>{DIRECCION}</font><br/>"
            f"<font size='8'>{TELEFONO}</font>",
            ParagraphStyle("hdr", fontName="Helvetica", fontSize=12, leading=16)
        )
        inner = Table([[logo_img, inst_txt]],
                      colWidths=[logo_w + 0.3*cm, 10*cm - logo_w])
        inner.setStyle(TableStyle([
            ("VALIGN",       (0,0), (-1,-1), "MIDDLE"),
            ("LEFTPADDING",  (1,0), (1,0),   6),
            ("RIGHTPADDING", (0,0), (-1,-1), 0),
            ("TOPPADDING",   (0,0), (-1,-1), 0),
            ("BOTTOMPADDING",(0,0), (-1,-1), 0),
        ]))
        col_izq_cell = inner
    else:
        col_izq_cell = Paragraph(
            f"<b>{INSTITUCION}</b><br/>"
            f"<font size='10'>{AREA}</font><br/>"
            f"<font size='8'>{DIRECCION}</font><br/>"
            f"<font size='8'>{TELEFONO}</font>",
            ParagraphStyle("hdr", fontName="Helvetica", fontSize=12, leading=16)
        )

    header_data = [[
        col_izq_cell,
        Paragraph(
            f"<b>{titulo}</b>",
            ParagraphStyle("tit", fontName="Helvetica-Bold", fontSize=14,
                           leading=18, alignment=TA_RIGHT, textColor=AZUL)
        ),
    ]]
    t = Table(header_data, colWidths=[11*cm, 7*cm])
    t.setStyle(TableStyle([
        ("VALIGN",        (0,0), (-1,-1), "TOP"),
        ("BOTTOMPADDING", (0,0), (-1,-1), 6),
    ]))
    story.append(t)
    story.append(HRFlowable(width="100%", thickness=1.5, color=AZUL, spaceAfter=8))

def _pie_pagina(canvas_obj, doc):
    canvas_obj.saveState()
    w, h = A4
    canvas_obj.setFillColor(GRIS)
    canvas_obj.setFont("Helvetica-Oblique", 7)
    canvas_obj.drawCentredString(w/2, 1.2*cm, EMAIL)
    canvas_obj.restoreState()

def _campo(label, valor, bold_valor=True):
    """Línea de campo: 'Label: **Valor**'"""
    cuerpo = _xml(valor)
    if bold_valor:
        cuerpo = f"<b>{cuerpo}</b>"
    return Paragraph(
        f"{_xml(label)}: {cuerpo}",
        ParagraphStyle("campo", fontName="Helvetica", fontSize=10, leading=15)
    )

def _xml(valor):
    """Escapa un dato antes de meterlo en el marcado de Paragraph.

    Sin esto, un nombre con ``&`` o ``<`` (por ejemplo "Reni & Simon") deja de
    ser texto y pasa a interpretarse como marcado, perdiendo el dato."""
    return (str(valor if valor is not None else "")
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))

def _domicilio_titular(inscripto):
    """Calle y número del titular, como ``('21 DE AGOSTO', '529')``.

    El número vive en ``numero_domicilio``. Sólo cuando esa columna está vacía
    se intenta separarlo del final de la calle, que es como quedaron cargadas
    algunas fichas viejas. Antes se usaba siempre esa adivinanza y el número se
    perdía en toda dirección que no terminara en dígitos."""
    if not inscripto:
        return "", ""
    calle = (inscripto.domicilio or "").strip()
    numero = str(inscripto.numero_domicilio or "").strip()
    if not numero:
        partes = calle.rsplit(" ", 1)
        if len(partes) == 2 and partes[1].isdigit():
            calle, numero = partes[0], partes[1]
    return calle.upper(), numero

def _seccion(titulo):
    return Paragraph(
        titulo,
        ParagraphStyle("sec", fontName="Helvetica", fontSize=9,
                       alignment=TA_CENTER, textColor=GRIS,
                       spaceBefore=10, spaceAfter=2)
    )

def _caja_texto(texto, altura=2.2*cm):
    """Rectángulo con texto, simula los cuadros del formulario original."""
    data = [[Paragraph(texto or "",
                       ParagraphStyle("caja", fontName="Helvetica",
                                      fontSize=9, leading=13))]]
    t = Table(data, colWidths=[18*cm], rowHeights=[altura])
    t.setStyle(TableStyle([
        ("BOX",           (0,0), (-1,-1), 0.5, NEGRO),
        ("LEFTPADDING",   (0,0), (-1,-1), 6),
        ("RIGHTPADDING",  (0,0), (-1,-1), 6),
        ("TOPPADDING",    (0,0), (-1,-1), 4),
        ("BOTTOMPADDING", (0,0), (-1,-1), 4),
        ("VALIGN",        (0,0), (-1,-1), "TOP"),
    ]))
    return t


# ════════════════════════════════════════════════════════════════════════════
# DOCUMENTO 1: ACTA DE AUDITORÍA
# ════════════════════════════════════════════════════════════════════════════

def doc_acta_auditoria(session, output_path: str, auditoria_id: int):
    from database.models import Auditoria, Establecimiento

    a = session.query(Auditoria).get(auditoria_id)
    if not a:
        raise ValueError(f"Auditoría {auditoria_id} no encontrada.")

    e = session.query(Establecimiento).get(a.codigo_establecimiento) if a.codigo_establecimiento else None
    inscripto = e.inscripto if e else None

    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=1.5*cm, bottomMargin=1.5*cm,
    )
    styles = {}
    story  = []

    _cabecera_institucional(story, "Acta de Auditoría", styles)

    num_str = str(int(a.numero_auditoria)) if a.numero_auditoria else ""
    fila1_data = [[
        Paragraph(f"Código Establecimiento: <b>{a.codigo_establecimiento or ''}</b>",
                  ParagraphStyle("f", fontName="Helvetica", fontSize=10)),
        Paragraph(f"Código Auditoría:",
                  ParagraphStyle("f", fontName="Helvetica", fontSize=10)),
        Table([[Paragraph(f"<b>{num_str}</b>",
                          ParagraphStyle("n", fontName="Helvetica-Bold",
                                         fontSize=11, alignment=TA_CENTER))]],
              colWidths=[2.5*cm],
              style=TableStyle([("BOX",(0,0),(-1,-1),1,NEGRO),
                                ("ALIGN",(0,0),(-1,-1),"CENTER")])),
        Paragraph(f"Fecha Auditoría:  <b>{_fmt_fecha(a.fecha_auditoria)}</b>",
                  ParagraphStyle("f", fontName="Helvetica", fontSize=10)),
    ]]
    t = Table(fila1_data, colWidths=[6*cm, 3.5*cm, 3*cm, 5.5*cm])
    t.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"MIDDLE"),
                           ("BOTTOMPADDING",(0,0),(-1,-1),4)]))
    story.append(t)

    nombre_estab = (e.nombre_establecimiento if e else "") or ""
    story.append(_campo("Nombre Establecimiento", nombre_estab.upper()))

    domicilio = ""
    num_dom   = ""
    localidad = ""
    cp        = ""
    if e:
        domicilio = (e.domicilio_establecimiento or "").upper()
        num_dom   = (e.numero_establecimiento or "").upper()
        localidad = (e.localidad_establecimiento or "").upper()
        cp        = str(e.codigo_postal or "")

    dom_data = [[
        Paragraph(f"Domicilio: <b>{domicilio}</b>",
                  ParagraphStyle("f", fontName="Helvetica", fontSize=10)),
        Paragraph(f"Nº: <b>{num_dom}</b>",
                  ParagraphStyle("f", fontName="Helvetica", fontSize=10)),
        Paragraph(f"Localidad: <b>{localidad}</b>",
                  ParagraphStyle("f", fontName="Helvetica", fontSize=10)),
        Paragraph(f"C.Postal: <b>{cp}</b>",
                  ParagraphStyle("f", fontName="Helvetica", fontSize=10)),
    ]]
    t2 = Table(dom_data, colWidths=[7*cm, 2.5*cm, 5.5*cm, 3*cm])
    t2.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"MIDDLE"),
                            ("BOTTOMPADDING",(0,0),(-1,-1),4)]))
    story.append(t2)

    titular = ""
    if inscripto:
        titular = f"{(inscripto.apellido_razonsocial or '').upper()} {(inscripto.nombres or '').upper()}".strip()
    story.append(_campo("Apellido y Nombres del Titular", titular))
    story.append(Spacer(1, 4))

    for titulo, texto, altura in [
        ("Alcances de la Auditoría",  a.alcances or "",         1.8*cm),
        ("Conformidades",             a.conformidades or "",    2.2*cm),
        ("No Conformidades",          a.no_conformidades or "", 2.2*cm),
        ("Conclusiones",              a.conclusiones or "",     2.2*cm),
        ("Material Adjunto",          a.material_adjunto or "", 1.5*cm),
    ]:
        story.append(_seccion(titulo))
        story.append(_caja_texto(texto, altura))

    story.append(Spacer(1, 6))
    pie_data = [[
        Paragraph(f"Acta Multifuncion Nº: {'_' * 14}",
                  ParagraphStyle("p", fontName="Helvetica", fontSize=10)),
        Paragraph(f"Anexo Auditoria Nº: {'_' * 16}",
                  ParagraphStyle("p", fontName="Helvetica", fontSize=10)),
    ]]
    story.append(Table(pie_data, colWidths=[9*cm, 9*cm]))

    story.append(Spacer(1, 0.8*cm))
    # Firma y aclaración una debajo de la otra, en dos columnas alineadas
    estilo_firma = ParagraphStyle("f", fontName="Helvetica", fontSize=9,
                                  alignment=TA_CENTER, leading=13)
    firma_data = [
        [Paragraph("." * 32 + "<br/>Firma del Auditado", estilo_firma),
         Paragraph("." * 32 + "<br/>Firma del Auditor", estilo_firma)],
        [Paragraph("." * 32 + "<br/>Aclaración", estilo_firma),
         Paragraph("." * 32 + "<br/>Aclaración", estilo_firma)],
    ]
    t_firma = Table(firma_data, colWidths=[9*cm, 9*cm])
    t_firma.setStyle(TableStyle([
        ("ALIGN",      (0,0), (-1,-1), "CENTER"),
        ("TOPPADDING", (0,1), (-1,1), 22),   # espacio entre firma y aclaración
    ]))
    story.append(t_firma)

    doc.build(story, onFirstPage=_pie_pagina, onLaterPages=_pie_pagina)
    return output_path


# ════════════════════════════════════════════════════════════════════════════
# DOCUMENTO 2: RECIBO DE PAGO DE INICIO DE TRÁMITE
# ════════════════════════════════════════════════════════════════════════════

def doc_recibo_inicio_tramite(session, output_path: str, codigo_inscripcion: int):
    """
    Recibo de pago del sellado abonado al iniciar el trámite de inscripción.
    Datos del titular (Inscripto) + monto_sellado + fecha_inicio_tramite.
    """
    from database.models import Inscripto, Establecimiento

    inscripto = session.query(Inscripto).get(codigo_inscripcion)
    if not inscripto:
        raise ValueError(f"Inscripto {codigo_inscripcion} no encontrado.")

    # Buscar el establecimiento asociado (puede haber más de uno, tomamos el primero activo)
    estab = (session.query(Establecimiento)
             .filter_by(codigo_inscripcion=codigo_inscripcion, baja=False)
             .first())
    if not estab:
        estab = (session.query(Establecimiento)
                 .filter_by(codigo_inscripcion=codigo_inscripcion)
                 .first())

    nombre_titular = f"{(inscripto.apellido_razonsocial or '').upper()} " \
                     f"{(inscripto.nombres or '').upper()}".strip()
    nombre_estab   = (estab.nombre_establecimiento or "").upper() if estab else "—"
    cod_estab      = estab.codigo_establecimiento if estab else "—"

    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )
    story = []

    _cabecera_institucional(story, "Recibo de Pago\nInicio de Trámite", {})
    story.append(Spacer(1, 0.4*cm))

    # Nº de recibo = código de inscripción
    story.append(Paragraph(
        f"Recibo Nº  <b>{inscripto.codigo_inscripcion}</b>",
        ParagraphStyle("nro", fontName="Helvetica-Bold", fontSize=13,
                       alignment=TA_RIGHT, textColor=AZUL)
    ))
    story.append(Spacer(1, 0.3*cm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=GRIS, spaceAfter=8))

    # Datos del titular
    def fila2(lbl1, val1, lbl2, val2, w1=4*cm, w2=7*cm, w3=3*cm, w4=4*cm):
        data = [[
            Paragraph(f"<b>{lbl1}:</b>",
                      ParagraphStyle("l", fontName="Helvetica-Bold", fontSize=10)),
            Paragraph(str(val1 or ""),
                      ParagraphStyle("v", fontName="Helvetica", fontSize=10)),
            Paragraph(f"<b>{lbl2}:</b>",
                      ParagraphStyle("l", fontName="Helvetica-Bold", fontSize=10)),
            Paragraph(str(val2 or ""),
                      ParagraphStyle("v", fontName="Helvetica", fontSize=10)),
        ]]
        t = Table(data, colWidths=[w1, w2, w3, w4])
        t.setStyle(TableStyle([
            ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
            ("TOPPADDING",    (0,0), (-1,-1), 4),
            ("BOTTOMPADDING", (0,0), (-1,-1), 4),
        ]))
        return t

    story.append(fila2(
        "Titular", nombre_titular,
        "Cód. Estab.", cod_estab,
        w1=3*cm, w2=9*cm, w3=3.5*cm, w4=2.5*cm,
    ))
    story.append(fila2(
        "Establecimiento", nombre_estab,
        "Localidad", (estab.localidad_establecimiento or "FIGHIERA").upper() if estab else "FIGHIERA",
        w1=3.5*cm, w2=8*cm, w3=3*cm, w4=3.5*cm,
    ))

    # Documento y CUIT
    doc_str  = f"{inscripto.tipo_documento or 'DNI'}  {inscripto.numero_documento or ''}"
    cuit_str = f"{inscripto.tipo_identificacion or 'CUIT'}  {inscripto.numero_identificacion or ''}"
    story.append(fila2(
        "Documento", doc_str,
        "CUIT/CUIL", cuit_str,
        w1=3.5*cm, w2=5.5*cm, w3=3.5*cm, w4=5.5*cm,
    ))

    # Domicilio
    dom_str  = f"{inscripto.domicilio or ''}  {inscripto.numero_domicilio or ''}".strip()
    prov_str = f"{inscripto.localidad or ''}  ({inscripto.provincia or ''})".strip()
    story.append(fila2(
        "Domicilio", dom_str,
        "Localidad", prov_str,
        w1=3.5*cm, w2=5.5*cm, w3=3.5*cm, w4=5.5*cm,
    ))

    story.append(Spacer(1, 0.5*cm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=GRIS, spaceAfter=8))

    # Concepto
    story.append(Paragraph(
        "<b>Concepto:</b>  Pago de sellado por inicio de trámite de inscripción "
        "en el Área de Alimentos — Municipalidad de Fighiera.",
        ParagraphStyle("concepto", fontName="Helvetica", fontSize=10, leading=14,
                       spaceAfter=12)
    ))

    # Fecha de inicio de trámite
    fecha_tramite = _fmt_fecha(inscripto.fecha_inicio_tramite) or "—"
    story.append(fila2(
        "Fecha inicio trámite", fecha_tramite,
        "Expediente Nº", str(inscripto.codigo_inscripcion),
        w1=4*cm, w2=5*cm, w3=3.5*cm, w4=5.5*cm,
    ))

    story.append(Spacer(1, 0.5*cm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=GRIS, spaceAfter=8))

    # Importe del sellado — recuadro destacado
    monto = inscripto.monto_sellado or 0.0
    total_data = [[
        Paragraph("IMPORTE ABONADO:",
                  ParagraphStyle("tp", fontName="Helvetica-Bold", fontSize=13,
                                 alignment=TA_RIGHT)),
        Paragraph(f"<b>{_fmt_moneda(monto)}</b>",
                  ParagraphStyle("tv", fontName="Helvetica-Bold", fontSize=15,
                                 textColor=AZUL, alignment=TA_RIGHT)),
    ]]
    t_total = Table(total_data, colWidths=[13*cm, 5*cm])
    t_total.setStyle(TableStyle([
        ("BACKGROUND",    (0,0), (-1,-1), AZUL_CLARO),
        ("TOPPADDING",    (0,0), (-1,-1), 8),
        ("BOTTOMPADDING", (0,0), (-1,-1), 8),
        ("LEFTPADDING",   (0,0), (-1,-1), 10),
        ("RIGHTPADDING",  (0,0), (-1,-1), 10),
        ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
    ]))
    story.append(t_total)

    story.append(Spacer(1, 0.8*cm))

    # Fecha y sello
    fecha_lugar_data = [[
        Paragraph(
            f"Fighiera,  {_fecha_larga_es()}",
            ParagraphStyle("fl", fontName="Helvetica", fontSize=10)
        ),
        Paragraph("SELLO DE PAGADO",
                  ParagraphStyle("s", fontName="Helvetica-Bold", fontSize=10,
                                 alignment=TA_CENTER, textColor=GRIS)),
    ]]
    sello_t = Table(fecha_lugar_data, colWidths=[9*cm, 9*cm], rowHeights=[3*cm])
    sello_t.setStyle(TableStyle([
        ("VALIGN",       (0,0), (0,0), "TOP"),
        ("VALIGN",       (1,0), (1,0), "BOTTOM"),
        ("BOX",          (1,0), (1,0), 1, GRIS),
        ("BOTTOMPADDING",(1,0), (1,0), 6),
        ("ALIGN",        (1,0), (1,0), "CENTER"),
    ]))
    story.append(sello_t)

    doc.build(story, onFirstPage=_pie_pagina, onLaterPages=_pie_pagina)
    return output_path


# ════════════════════════════════════════════════════════════════════════════
# DOCUMENTO 3: RECIBO DE TRANSACCIÓN O DETALLE DE SELECCIÓN
# ════════════════════════════════════════════════════════════════════════════

def doc_recibo_transaccion(session, output_path: str, codigos_deuda: list):
    """
    Genera un documento con la selección de deudas. 
    Cambia el título automáticamente según el estado de pago e incluye el medio de pago.
    """
    from database.models import Deuda, Establecimiento
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT

    if not codigos_deuda:
        raise ValueError("No se indicaron deudas para el documento.")

    deudas = session.query(Deuda).filter(
        Deuda.codigo_deuda.in_(codigos_deuda)
    ).order_by(Deuda.anio, Deuda.periodo).all()

    if not deudas:
        raise ValueError("No se encontraron las deudas indicadas.")

    # Lógica de título inteligente
    todas_pagadas = all(d.pago for d in deudas)
    titulo_doc = "Recibo de Pago\nTransacción" if todas_pagadas else "Detalle de Deuda\nSelección"

    codigo_estab = deudas[0].codigo_establecimiento
    e = session.query(Establecimiento).get(codigo_estab.upper())
    nombre_estab = (e.nombre_establecimiento or "").upper() if e else codigo_estab

    # OBTENER MEDIO DE PAGO: Buscamos qué medio se usó (solo aplica si están pagadas)
    medios = list(set((d.medio_pago or "EFECTIVO") for d in deudas if d.pago))
    txt_medio = " / ".join(medios) if medios else ""

    from utils.tasas import obtener_reglas_mora
    reglas_mora = obtener_reglas_mora(session)
    filas = []
    total_final = 0.0
    for d in deudas:
        if d.vencimiento and not d.pago:
            meses, _, actualizado = _calcular_interes(
                d.importe or 0.0, d.vencimiento, reglas_mora.deuda_mensual_pct)
            int_dinero = actualizado - (d.importe or 0.0)
        else:
            importe_sin_mora = ((d.monto_abonado or d.importe or 0.0)
                                if d.pago else (d.importe or 0.0))
            meses, int_dinero, actualizado = 0, 0.0, importe_sin_mora

        total_final += actualizado
        filas.append({
            "periodo":    d.periodo,
            "anio":       d.anio,
            "nominal":    d.importe,
            "tiempo":     meses if not d.pago else "-",
            "estado":     "PAGADO" if d.pago else "IMPAGO",
            "int_acum":   int_dinero,
            "actualizado":actualizado,
        })

    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )
    story = []

    _cabecera_institucional(story, titulo_doc, {})
    story.append(Spacer(1, 0.3*cm))

    story.append(Paragraph(f"Código Establecimiento: <b>{codigo_estab}</b>", ParagraphStyle("f", fontName="Helvetica", fontSize=11)))
    story.append(Paragraph(f"Nombre Establecimiento: <b>{nombre_estab}</b>", ParagraphStyle("f", fontName="Helvetica", fontSize=11)))
    story.append(Paragraph(f"Fecha de emisión: <b>{_fecha_larga_es()}</b>", ParagraphStyle("f", fontName="Helvetica", fontSize=10, textColor=colors.HexColor("#555555"))))
    story.append(Spacer(1, 0.4*cm))

    encabezado = [
        Paragraph("<b>Período</b>", ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=9, alignment=TA_CENTER, textColor=colors.white)),
        Paragraph("<b>Año</b>", ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=9, alignment=TA_CENTER, textColor=colors.white)),
        Paragraph("<b>Imp. Nominal</b>", ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=9, alignment=TA_CENTER, textColor=colors.white)),
        Paragraph("<b>Mora</b>", ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=9, alignment=TA_CENTER, textColor=colors.white)),
        Paragraph("<b>Estado</b>", ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=9, alignment=TA_CENTER, textColor=colors.white)),
        Paragraph("<b>Int. Acum.</b>", ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=9, alignment=TA_CENTER, textColor=colors.white)),
        Paragraph("<b>Total</b>", ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=9, alignment=TA_CENTER, textColor=colors.white)),
    ]
    col_w = [1.8*cm, 1.4*cm, 2.5*cm, 1.5*cm, 2.5*cm, 2.5*cm, 3.8*cm]

    tabla_data = [encabezado]
    for f in filas:
        tabla_data.append([
            str(f["periodo"] or ""),
            str(f["anio"] or ""),
            _fmt_moneda(f["nominal"]),
            str(f["tiempo"]),
            f["estado"],
            _fmt_moneda(f["int_acum"]) if f["estado"] == "IMPAGO" else "-",
            _fmt_moneda(f["actualizado"]),
        ])

    t = Table(tabla_data, colWidths=col_w, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND",    (0,0), (-1,0), AZUL),
        ("TEXTCOLOR",     (0,0), (-1,0), colors.white),
        ("FONTNAME",      (0,0), (-1,0), "Helvetica-Bold"),
        ("FONTSIZE",      (0,0), (-1,-1), 9),
        ("ALIGN",         (0,0), (-1,0), "CENTER"),
        ("ALIGN",         (0,1), (-1,-1), "CENTER"),
        ("ROWBACKGROUNDS",(0,1), (-1,-1), [colors.white, GRIS_FILA]),
        ("GRID",          (0,0), (-1,-1), 0.3, colors.HexColor("#cccccc")),
        ("TOPPADDING",    (0,0), (-1,-1), 4),
        ("BOTTOMPADDING", (0,0), (-1,-1), 4),
    ]))
    story.append(t)
    story.append(Spacer(1, 0.4*cm))

    # MODIFICACIÓN: Agregamos el Medio de Pago en la fila del total
    lbl_total = "TOTAL ABONADO:" if todas_pagadas else "TOTAL A PAGAR:"
    lbl_medio = f"Medio de Pago: <b>{txt_medio}</b>" if todas_pagadas and txt_medio else ""
    
    total_data = [[
        Paragraph(lbl_medio, ParagraphStyle("medio", fontName="Helvetica", fontSize=10, alignment=TA_LEFT, textColor=GRIS)),
        Paragraph(lbl_total, ParagraphStyle("tp", fontName="Helvetica-Bold", fontSize=12, alignment=TA_RIGHT)),
        Paragraph(f"<b>{_fmt_moneda(total_final)}</b>", ParagraphStyle("tv", fontName="Helvetica-Bold", fontSize=13, textColor=AZUL, alignment=TA_RIGHT)),
    ]]
    # Distribuimos el ancho de la tabla final para acomodar el nuevo texto
    story.append(Table(total_data, colWidths=[6*cm, 6*cm, 4*cm]))

    doc.build(story, onFirstPage=_pie_pagina, onLaterPages=_pie_pagina)
    return output_path


# ════════════════════════════════════════════════════════════════════════════
# DOCUMENTO 4: RECIBO TASA INSCRIPCIÓN ÁREA DE ALIMENTOS
# ════════════════════════════════════════════════════════════════════════════

def doc_recibo_tasa_inscripcion(session, output_path: str, codigo_establecimiento: str):
    from database.models import Establecimiento, Anexo1, Anexo2, Anexo3, Rubro

    e = session.query(Establecimiento).get(codigo_establecimiento.upper())
    if not e:
        raise ValueError(f"Establecimiento {codigo_establecimiento} no encontrado.")

    inscripto = e.inscripto
    rubro_nombre = e.rubro_rel.nombre if e.rubro_rel else ""

    def nombre_anexo(model, aid):
        if not aid:
            return ""
        obj = session.query(model).get(aid)
        return obj.nombre if obj else ""

    an1 = nombre_anexo(Anexo1, e.anexo1_id)
    an2 = nombre_anexo(Anexo2, e.anexo2_id)
    an3 = nombre_anexo(Anexo3, e.anexo3_id)

    nro_recibo = int(e.codigo_inscripcion or 0)
    fecha_str  = _fmt_fecha(datetime.now())

    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )
    story = []

    _cabecera_institucional(story, "Recibo Tasa Inscripción\nÁrea de Alimentos", {})
    story.append(Spacer(1, 0.3*cm))

    enc_data = [[
        Paragraph(f"Nº: <b>{nro_recibo}</b>",
                  ParagraphStyle("f", fontName="Helvetica", fontSize=11)),
        Paragraph(f"Código Establecimiento: <b>{e.codigo_establecimiento}</b>",
                  ParagraphStyle("f", fontName="Helvetica", fontSize=11)),
        Paragraph(f"Localidad: <b>{(e.localidad_establecimiento or 'FIGHIERA').upper()}</b>",
                  ParagraphStyle("f", fontName="Helvetica", fontSize=11)),
    ]]
    story.append(Table(enc_data, colWidths=[4*cm, 8*cm, 6*cm]))
    story.append(HRFlowable(width="100%", thickness=0.5, color=GRIS, spaceAfter=6))

    story.append(_campo("Nombre Establecimiento",
                        (e.nombre_establecimiento or "").upper()))

    dom_data = [[
        Paragraph(f"Domicilio: <b>{(e.domicilio_establecimiento or '').upper()}</b>",
                  ParagraphStyle("f", fontName="Helvetica", fontSize=10)),
        Paragraph(f"Localidad: <b>{(e.localidad_establecimiento or '').upper()}</b>",
                  ParagraphStyle("f", fontName="Helvetica", fontSize=10)),
    ]]
    story.append(Table(dom_data, colWidths=[9*cm, 9*cm]))

    story.append(Spacer(1, 0.5*cm))
    story.append(HRFlowable(width="100%", thickness=0.3, color=GRIS, spaceAfter=4))

    rubros_data = [
        ["Rubro:", rubro_nombre, "Monto:", _fmt_moneda(e.monto)],
        ["Anexos:", an1 or "—", "Monto:", _fmt_moneda(e.monto1) if an1 else "$ 0,00"],
        ["",        an2 or "",   "Monto:", _fmt_moneda(e.monto2) if an2 else "$ 0,00"],
        ["",        an3 or "",   "Monto:", _fmt_moneda(e.monto3) if an3 else "$ 0,00"],
    ]
    t = Table(rubros_data, colWidths=[2.5*cm, 9.5*cm, 2.5*cm, 3.5*cm])
    t.setStyle(TableStyle([
        ("FONTNAME",  (0,0), (0,-1), "Helvetica-Bold"),
        ("FONTNAME",  (2,0), (2,-1), "Helvetica-Bold"),
        ("FONTNAME",  (3,0), (3,-1), "Helvetica"),
        ("FONTSIZE",  (0,0), (-1,-1), 10),
        ("ALIGN",     (3,0), (3,-1), "RIGHT"),
        ("VALIGN",    (0,0), (-1,-1), "MIDDLE"),
        ("TOPPADDING",    (0,0), (-1,-1), 3),
        ("BOTTOMPADDING", (0,0), (-1,-1), 3),
    ]))
    story.append(t)

    story.append(HRFlowable(width="100%", thickness=0.3, color=GRIS, spaceAfter=4))

    total_data = [[
        Paragraph("Importe Total:",
                  ParagraphStyle("it", fontName="Helvetica-Bold", fontSize=12,
                                 alignment=TA_RIGHT)),
        Paragraph(f"<b>{_fmt_moneda(e.monto_total)}</b>",
                  ParagraphStyle("iv", fontName="Helvetica-Bold", fontSize=14,
                                 textColor=AZUL, alignment=TA_RIGHT)),
    ]]
    story.append(Table(total_data, colWidths=[14*cm, 4*cm]))

    story.append(Spacer(1, 0.8*cm))

    fecha_lugar_data = [[
        Paragraph(
            f"Fighiera  {_fecha_larga_es()}",
            ParagraphStyle("fl", fontName="Helvetica", fontSize=10)
        ),
        Paragraph("SELLO DE PAGADO",
                  ParagraphStyle("s", fontName="Helvetica-Bold", fontSize=10,
                                 alignment=TA_CENTER, textColor=GRIS)),
    ]]
    sello_t = Table(fecha_lugar_data, colWidths=[9*cm, 9*cm],
                    rowHeights=[3*cm])
    sello_t.setStyle(TableStyle([
        ("VALIGN",       (0,0), (0,0), "TOP"),
        ("VALIGN",       (1,0), (1,0), "BOTTOM"),
        ("BOX",          (1,0), (1,0), 1, GRIS),
        ("BOTTOMPADDING",(1,0), (1,0), 6),
        ("ALIGN",        (1,0), (1,0), "CENTER"),
    ]))
    story.append(sello_t)

    doc.build(story, onFirstPage=_pie_pagina, onLaterPages=_pie_pagina)
    return output_path


# ════════════════════════════════════════════════════════════════════════════
# DOCUMENTO 5: BOLETAS DE TASA POR EMISIÓN
# ════════════════════════════════════════════════════════════════════════════

def doc_boletas_tasa_emision(session, output_path: str, periodo: int, anio: int):
    """Genera dos comprobantes A5 apaisados en una hoja A4 troquelada.

    Cada mitad contiene un comercio: comprobante completo a la izquierda y dos
    talones recortables a la derecha. Los datos siguen ``LIQUIDACIÓN_TASA``;
    el diseño se reconstruyó con los ejemplares impresos usados por el área.
    """
    from sqlalchemy import func
    from reportlab.lib.pagesizes import landscape
    from database.models import (Emision, Establecimiento, Rubro, Anexo1,
                                 Anexo2, Anexo3)

    # LIQUIDACIÓN_TASA parte de ESTABLECIMIENTOS y usa los cuatro componentes
    # vigentes. DEUDAS sólo aporta el número de boleta y el estado de pago.
    establecimientos = (session.query(Establecimiento)
                         .filter(func.trim(Establecimiento.codigo_establecimiento) != "",
                                 Establecimiento.estado_tramite != "BAJA")
                         .order_by(Establecimiento.codigo_establecimiento)
                         .all())
    if not establecimientos:
        raise ValueError("No hay establecimientos habilitados para liquidar.")

    from utils.tasas import obtener_reglas_mora, importes_mora_emision_access
    emision = session.query(Emision).get(f"{periodo}-{anio}")
    if not emision:
        raise ValueError("No existe la configuración de vencimientos del período.")

    reglas_mora = obtener_reglas_mora(session, emision.vencimiento)

    catalogos = (
        {r.id_rubro: r.nombre or "" for r in session.query(Rubro).all()},
        {r.id_rubro: r.nombre or "" for r in session.query(Anexo1).all()},
        {r.id_rubro: r.nombre or "" for r in session.query(Anexo2).all()},
        {r.id_rubro: r.nombre or "" for r in session.query(Anexo3).all()},
    )

    # El diseño interno usa coordenadas A4 apaisadas y se reduce exactamente a
    # A5 apaisado. Dos mitades A5 forman la hoja A4 vertical troquelada.
    virtual_size = landscape(A4)
    page_w, page_h = virtual_size
    sheet_w, sheet_h = A4
    half_h = sheet_h / 2
    escala = sheet_w / page_w
    split_x = page_w / 2
    c = pdfcanvas.Canvas(output_path, pagesize=A4)
    c.setTitle(f"Tasas Área de Alimentos - Período {periodo}/{anio}")

    def texto_ajustado(texto, x, y, ancho, tam=9, negrita=False, alinear="left"):
        texto = str(texto or "").strip()
        fuente = "Helvetica-Bold" if negrita else "Helvetica"
        actual = float(tam)
        while actual > 6 and c.stringWidth(texto, fuente, actual) > ancho:
            actual -= 0.25
        if c.stringWidth(texto, fuente, actual) > ancho:
            while texto and c.stringWidth(texto + "...", fuente, actual) > ancho:
                texto = texto[:-1]
            texto += "..."
        c.setFont(fuente, actual)
        if alinear == "right":
            c.drawRightString(x + ancho, y, texto)
        elif alinear == "center":
            c.drawCentredString(x + ancho / 2, y, texto)
        else:
            c.drawString(x, y, texto)

    def tabla_importes(x, y, w, h, base, primera, segunda):
        # Cuatro columnas: instancia, fecha, recargo e importe total.
        col = [0, w * .22, w * .55, w * .76, w]
        c.setStrokeColor(colors.HexColor("#777777"))
        c.setLineWidth(.55)
        c.rect(x, y, w, h)
        for pos in col[2:-1]:
            c.line(x + pos, y, x + pos, y + h)
        header_y = y + h - 15
        texto_ajustado("Fecha Venc.", x + col[1], header_y,
                       col[2] - col[1], 8, True, "center")
        texto_ajustado("Recargo", x + col[2], header_y,
                       col[3] - col[2], 8, True, "center")
        texto_ajustado("Importe", x + col[3], header_y,
                       col[4] - col[3], 8, True, "center")
        filas = [
            ("", emision.vencimiento, 0.0, base),
            ("1 Mora:", emision.primer_mora, primera - base, primera),
            ("2 Mora:", emision.segunda_mora, segunda - base, segunda),
        ]
        for idx, (etiqueta, fecha, recargo, importe) in enumerate(filas):
            fy = y + h - 31 - idx * 17
            texto_ajustado(etiqueta, x + 4, fy, col[1] - 7, 8, True)
            texto_ajustado(_fmt_fecha(fecha), x + col[1] + 2, fy,
                           col[2] - col[1] - 5, 8, False, "right")
            if recargo:
                texto_ajustado(_fmt_moneda(recargo), x + col[2] + 2, fy,
                               col[3] - col[2] - 5, 8, False, "right")
            texto_ajustado(_fmt_moneda(importe), x + col[3] + 2, fy,
                           col[4] - col[3] - 5, 8, True, "right")

    # El troquel físico no cae exactamente donde termina el primer talón, así
    # que el encabezado del segundo baja para no quedar montado sobre el corte.
    BAJAR_TITULO_2DO_TALON = 18

    def talon(x, y, w, h, codigo, base, primera, segunda, bajar_titulo=0):
        titulo_y = y + h - 45 - bajar_titulo
        texto_ajustado("COMUNA DE FIGHIERA", x, titulo_y, w, 13, True, "center")
        texto_ajustado("TASA ÁREA DE ALIMENTOS", x, titulo_y - 22, w, 13, True, "center")
        texto_ajustado("Código Establecimiento:", x + 8, titulo_y - 48,
                       125, 9, True)
        texto_ajustado(codigo, x + 136, titulo_y - 48, w - 144, 9, True)
        tabla_x = x + 132
        tabla_y = y + 45
        tabla_w = w - 145
        tabla_importes(tabla_x, tabla_y, tabla_w, 82, base, primera, segunda)
        texto_ajustado("Período:", x + 8, tabla_y + 55, 65, 11, True)
        texto_ajustado(periodo, x + 76, tabla_y + 55, 45, 11, False, "right")
        texto_ajustado("Año:", x + 8, tabla_y + 23, 65, 11, True)
        texto_ajustado(anio, x + 76, tabla_y + 23, 45, 11, False, "right")

    for index, establecimiento in enumerate(establecimientos):
        codigo = establecimiento.codigo_establecimiento or "SIN CÓDIGO"
        nombre = (establecimiento.nombre_establecimiento or "").upper()
        inscripto = establecimiento.inscripto
        titular = " ".join(filter(None, [
            inscripto.apellido_razonsocial if inscripto else "",
            inscripto.nombres if inscripto else "",
        ])).upper()
        importe_vigente = establecimiento.monto_total
        base, primera, segunda = importes_mora_emision_access(
            importe_vigente, reglas_mora)

        c.saveState()
        c.translate(0, half_h if index % 2 == 0 else 0)
        c.scale(escala, escala)

        # Comprobante completo (izquierda).
        lx, lw = 28, split_x - 48
        if _os_logo.path.exists(LOGO_PATH):
            c.drawImage(ImageReader(LOGO_PATH), lx, page_h - 88,
                        width=52, height=52, preserveAspectRatio=True,
                        mask="auto", anchor="c")
        texto_ajustado(INSTITUCION, lx + 62, page_h - 43, lw - 62, 17, True)
        texto_ajustado(AREA, lx + 62, page_h - 61, lw - 62, 11, True)
        texto_ajustado(DIRECCION, lx + 62, page_h - 76, lw - 62, 7.5)
        texto_ajustado(TELEFONO, lx + 62, page_h - 90, lw - 62, 8)

        c.setStrokeColor(colors.HexColor("#777777"))
        c.setLineWidth(.6)
        c.rect(lx, 405, lw, 78)
        texto_ajustado("Titular:", lx + 4, 463, 55, 9, True)
        texto_ajustado(titular, lx + 63, 463, lw - 70, 9, True)
        texto_ajustado("Domicilio:", lx + 4, 441, 60, 9, True)
        texto_ajustado(inscripto.domicilio if inscripto else "", lx + 65, 441,
                       190, 9)
        texto_ajustado("N.º", lx + 258, 441, 24, 9, True)
        texto_ajustado(inscripto.numero_domicilio if inscripto else "",
                       lx + 283, 441, lw - 287, 9)
        texto_ajustado("Localidad:", lx + 4, 418, 60, 9, True)
        texto_ajustado(inscripto.localidad if inscripto else "", lx + 65, 418,
                       150, 9)
        texto_ajustado("CP:", lx + 220, 418, 26, 9, True)
        texto_ajustado(inscripto.codigo_postal if inscripto else "", lx + 248,
                       418, 44, 9)
        texto_ajustado(inscripto.provincia if inscripto else "", lx + 298, 418,
                       lw - 302, 9, True, "right")

        c.rect(lx, 350, lw, 47)
        texto_ajustado("Establecimiento:", lx + 4, 378, 88, 9, True)
        texto_ajustado(nombre, lx + 95, 378, lw - 100, 9, True)
        texto_ajustado("Calle:", lx + 4, 358, 38, 9, True)
        texto_ajustado(establecimiento.domicilio_establecimiento, lx + 44, 358,
                       145, 9)
        texto_ajustado("N.º:", lx + 193, 358, 25, 9, True)
        texto_ajustado(establecimiento.numero_establecimiento, lx + 220, 358,
                       43, 9)
        texto_ajustado(establecimiento.localidad_establecimiento, lx + 267, 358,
                       68, 9, False, "center")
        texto_ajustado(establecimiento.codigo_postal, lx + 338, 358,
                       lw - 342, 9, False, "right")

        tabla_importes(lx, 259, 250, 84, base, primera, segunda)
        c.rect(lx + 255, 259, lw - 255, 84)
        texto_ajustado("Código Establecimiento:", lx + 259, 324,
                       lw - 263, 8, True, "center")
        texto_ajustado(codigo, lx + 259, 309, lw - 263, 9, True, "center")
        c.line(lx + 255, 301, lx + lw, 301)
        texto_ajustado("Período:", lx + 260, 283, 56, 9, True)
        texto_ajustado(periodo, lx + 319, 283, lw - 323, 9, False, "right")
        texto_ajustado("Año:", lx + 260, 266, 56, 9, True)
        texto_ajustado(anio, lx + 319, 266, lw - 323, 9, False, "right")

        texto_ajustado("DETALLE DE RUBRO Y ANEXOS", lx, 239, lw, 10, True)
        c.rect(lx, 112, lw, 116)
        ids = [establecimiento.rubro_id, establecimiento.anexo1_id,
               establecimiento.anexo2_id, establecimiento.anexo3_id]
        montos = [establecimiento.monto, establecimiento.monto1,
                  establecimiento.monto2, establecimiento.monto3]
        for n, (catalogo, rid, monto) in enumerate(zip(catalogos, ids, montos)):
            fy = 201 - n * 23
            texto_ajustado(catalogo.get(rid, "") if rid is not None else "",
                           lx + 10, fy, lw - 115, 9, bool(rid))
            texto_ajustado(_fmt_moneda(monto or 0.0), lx + lw - 105, fy,
                           95, 9, True, "right")

        # Dos talones idénticos para recaudación y contribuyente.
        rx, rw = split_x + 12, page_w - split_x - 24
        talon(rx, page_h / 2 + 4, rw, page_h / 2 - 14,
              codigo, base, primera, segunda)
        talon(rx, 10, rw, page_h / 2 - 14,
              codigo, base, primera, segunda,
              bajar_titulo=BAJAR_TITULO_2DO_TALON)

        c.restoreState()
        if index % 2 == 1 or index == len(establecimientos) - 1:
            c.showPage()

    c.save()
    return output_path


# ════════════════════════════════════════════════════════════════════════════
# DOCUMENTO 6: DETALLE DE DEUDA / ESTADO DE CUENTA
# ════════════════════════════════════════════════════════════════════════════

def doc_detalle_deuda(session, output_path: str, codigo_establecimiento: str,
                      solo_impagas=True, modo_mora: str = "consolidada"):
    from database.models import Establecimiento, Deuda

    e = session.query(Establecimiento).get(codigo_establecimiento.upper())
    if not e:
        raise ValueError(f"Establecimiento {codigo_establecimiento} no encontrado.")

    q = session.query(Deuda).filter_by(codigo_establecimiento=codigo_establecimiento.upper())
    if solo_impagas:
        q = q.filter(Deuda.pago == False)
    deudas = q.order_by(Deuda.anio, Deuda.periodo).all()

    if modo_mora not in {"consolidada", "simple", "sin_interes"}:
        raise ValueError("Modo de mora desconocido.")
    from utils.tasas import (obtener_reglas_mora,
                             calcular_recargo_simple_access)
    reglas_mora = obtener_reglas_mora(session)
    filas = []
    total_a_pagar = 0.0
    for d in deudas:
        if d.vencimiento and not d.pago and modo_mora == "consolidada":
            meses, int_porcentaje, actualizado = _calcular_interes(
                d.importe or 0.0, d.vencimiento, reglas_mora.deuda_mensual_pct)
            int_dinero = actualizado - (d.importe or 0.0)
        elif d.vencimiento and not d.pago and modo_mora == "simple":
            int_dinero, actualizado = calcular_recargo_simple_access(
                d.importe, d.vencimiento,
                porcentaje=reglas_mora.deuda_simple_pct)
            meses = (f"{reglas_mora.deuda_simple_pct:g}%"
                     if int_dinero else "0%")
        else:
            importe_sin_mora = ((d.monto_abonado or d.importe or 0.0)
                                if d.pago else (d.importe or 0.0))
            meses, int_dinero, actualizado = 0, 0.0, importe_sin_mora

        # SOLUCIÓN: Solo sumamos al "Total Adeudado" si la deuda no está pagada
        if not d.pago:
            total_a_pagar += actualizado

        filas.append({
            "periodo":    d.periodo,
            "anio":       d.anio,
            "nominal":    d.importe,
            "tiempo":     meses if not d.pago else "-",
            "estado":     "PAGADO" if d.pago else "IMPAGO",
            "int_acum":   int_dinero,
            "actualizado":actualizado,
            "pagado":     d.pago,
        })

    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )
    story = []

    # SOLUCIÓN: Título cambia automáticamente si es solo deuda o historial
    subtitulo_mora = {
        "consolidada": "Mora consolidada mensual",
        "simple": "Recargo simple por vencimiento",
        "sin_interes": "Sin intereses",
    }[modo_mora]
    titulo_doc = (("Detalle de Deudas\n" if solo_impagas else "Estado de Cuenta\n")
                  + f"({subtitulo_mora})")
    _cabecera_institucional(story, titulo_doc, {})
    story.append(Spacer(1, 0.3*cm))

    story.append(Paragraph(
        f"Código Establecimiento: <b>{e.codigo_establecimiento}</b>",
        ParagraphStyle("f", fontName="Helvetica", fontSize=11)))
    story.append(Paragraph(
        f"Nombre Establecimiento: <b>{(e.nombre_establecimiento or '').upper()}</b>",
        ParagraphStyle("f", fontName="Helvetica", fontSize=11)))
    story.append(Spacer(1, 0.4*cm))

    encabezado = [
        Paragraph("<b>Período</b>", ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=9, alignment=TA_CENTER, textColor=colors.white)),
        Paragraph("<b>Año</b>", ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=9, alignment=TA_CENTER, textColor=colors.white)),
        Paragraph("<b>Imp. Nominal</b>", ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=9, alignment=TA_CENTER, textColor=colors.white)),
        Paragraph("<b>Mora</b>", ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=9, alignment=TA_CENTER, textColor=colors.white)),
        Paragraph("<b>Estado</b>", ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=9, alignment=TA_CENTER, textColor=colors.white)),
        Paragraph("<b>Int. Acum.</b>", ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=9, alignment=TA_CENTER, textColor=colors.white)),
        Paragraph("<b>Total</b>", ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=9, alignment=TA_CENTER, textColor=colors.white)),
    ]
    col_w = [1.8*cm, 1.4*cm, 2.5*cm, 1.5*cm, 2.5*cm, 2.5*cm, 2.8*cm]

    tabla_data = [encabezado]
    for f in filas:
        tabla_data.append([
            str(f["periodo"] or ""),
            str(f["anio"] or ""),
            _fmt_moneda(f["nominal"]),
            str(f["tiempo"]),
            f["estado"],
            _fmt_moneda(f["int_acum"]) if not f["pagado"] else "-",
            _fmt_moneda(f["actualizado"]),
        ])

    t = Table(tabla_data, colWidths=col_w, repeatRows=1)
    style = TableStyle([
        ("BACKGROUND",    (0,0), (-1,0), AZUL),
        ("TEXTCOLOR",     (0,0), (-1,0), colors.white),
        ("FONTNAME",      (0,0), (-1,0), "Helvetica-Bold"),
        ("FONTSIZE",      (0,0), (-1,0), 9),
        ("ALIGN",         (0,0), (-1,0), "CENTER"),
        ("FONTNAME",      (0,1), (-1,-1), "Helvetica"),
        ("FONTSIZE",      (0,1), (-1,-1), 9),
        ("ALIGN",         (0,1), (-1,-1), "CENTER"),
        ("ROWBACKGROUNDS",(0,1), (-1,-1), [colors.white, GRIS_FILA]),
        ("GRID",          (0,0), (-1,-1), 0.3, colors.HexColor("#cccccc")),
        ("TOPPADDING",    (0,0), (-1,-1), 4),
        ("BOTTOMPADDING", (0,0), (-1,-1), 4),
    ])
    t.setStyle(style)
    story.append(t)

    story.append(Spacer(1, 0.4*cm))
    
    total_data = [[
        Paragraph("TOTAL ADEUDADO:", ParagraphStyle("tp", fontName="Helvetica-Bold", fontSize=12, alignment=TA_RIGHT)),
        Paragraph(f"<b>{_fmt_moneda(total_a_pagar)}</b>", ParagraphStyle("tv", fontName="Helvetica-Bold", fontSize=13, textColor=AZUL, alignment=TA_RIGHT)),
    ]]
    story.append(Table(total_data, colWidths=[11*cm, 4*cm]))

    story.append(Spacer(1, 0.5*cm))
    story.append(Paragraph(f"Fighiera  {_fecha_larga_es()}", ParagraphStyle("fecha", fontName="Helvetica", fontSize=10, alignment=TA_RIGHT)))
    story.append(Spacer(1, 0.3*cm))

    doc.build(story, onFirstPage=_pie_pagina, onLaterPages=_pie_pagina)
    return output_path


# ════════════════════════════════════════════════════════════════════════════
# DOCUMENTO 6: CERTIFICADO DE INSCRIPCIÓN
# ════════════════════════════════════════════════════════════════════════════

def doc_certificado_inscripcion(session, output_path: str, codigo_establecimiento: str):
    from database.models import Establecimiento, Anexo1, Anexo2, Anexo3

    e = session.query(Establecimiento).get(codigo_establecimiento.upper())
    if not e:
        raise ValueError(f"Establecimiento {codigo_establecimiento} no encontrado.")

    inscripto = e.inscripto
    rubro_nombre = e.rubro_rel.nombre if e.rubro_rel else ""

    def nombre_anexo(model, aid):
        if not aid:
            return None
        obj = session.query(model).get(aid)
        return obj.nombre if obj else None

    an1 = nombre_anexo(Anexo1, e.anexo1_id)
    an2 = nombre_anexo(Anexo2, e.anexo2_id)
    an3 = nombre_anexo(Anexo3, e.anexo3_id)
    anexos_str = ", ".join(a for a in [an1, an2, an3] if a) or "—"

    nro_expediente = inscripto.codigo_inscripcion if inscripto else ""
    # strftime usa el locale del sistema y salía "Wednesday, 29 de july de 2026".
    fecha_str = _fecha_larga_es()
    localidad_fecha = f"Fighiera  {fecha_str}"

    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=2.5*cm, rightMargin=2.5*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )
    story = []

    _cabecera_institucional(story, "Certificado de Inscripción", {})
    story.append(Spacer(1, 0.3*cm))

    story.append(Paragraph(
        f"Expediente Nº  <b>{nro_expediente}</b>",
        ParagraphStyle("exp", fontName="Helvetica", fontSize=11,
                       alignment=TA_RIGHT)
    ))
    story.append(Spacer(1, 0.5*cm))

    def fila2(lbl1, val1, lbl2, val2, w1=4*cm, w2=7*cm, w3=3*cm, w4=4*cm):
        # Una etiqueta vacía se usa para dejar la columna en blanco: sin esta
        # guarda quedaba un ":" suelto en el formulario.
        etq = lambda t: Paragraph(f"{_xml(t)}:" if str(t or "").strip() else "",
                                  ParagraphStyle("l", fontName="Helvetica-Bold", fontSize=10))
        val = lambda v: Paragraph(_xml(v),
                                  ParagraphStyle("v", fontName="Helvetica", fontSize=10))
        data = [[etq(lbl1), val(val1), etq(lbl2), val(val2)]]
        t = Table(data, colWidths=[w1, w2, w3, w4])
        t.setStyle(TableStyle([
            ("VALIGN",        (0,0),(-1,-1), "MIDDLE"),
            ("TOPPADDING",    (0,0),(-1,-1), 3),
            ("BOTTOMPADDING", (0,0),(-1,-1), 3),
        ]))
        return t

    def fila1(lbl, val, bold_val=True):
        # Sin la guarda, bold_val=False producía "<></>" y ReportLab imprimía
        # los signos < y > sueltos al lado del dato.
        cuerpo = _xml(val)
        if bold_val:
            cuerpo = f"<b>{cuerpo}</b>"
        return Paragraph(
            f"<b>{_xml(lbl)}:</b>  {cuerpo}",
            ParagraphStyle("f1", fontName="Helvetica", fontSize=10, leading=15,
                           spaceBefore=2, spaceAfter=2)
        )

    story.append(fila1("Código Establecimiento", e.codigo_establecimiento))
    story.append(fila1("Nombre Establecimiento", (e.nombre_establecimiento or "").upper()))

    domicilio_completo = f"{(e.domicilio_establecimiento or '').upper()} {(e.numero_establecimiento or '')}".strip()
    story.append(fila2(
        "Domicilio",  domicilio_completo,
        "Localidad",  (e.localidad_establecimiento or "FIGHIERA").upper(),
        w1=3*cm, w2=8*cm, w3=3*cm, w4=4*cm
    ))

    tel_comercial = (e.telefono_establecimiento or "") if e else ""
    story.append(fila2(
        "Teléfono Comercial", tel_comercial,
        "Nº", str(e.numero_establecimiento or ""),
        w1=4.5*cm, w2=5.5*cm, w3=1.5*cm, w4=6.5*cm
    ))

    story.append(Spacer(1, 0.3*cm))
    story.append(HRFlowable(width="100%", thickness=0.4, color=GRIS, spaceAfter=6))

    titular_nombre = ""
    if inscripto:
        titular_nombre = f"{(inscripto.apellido_razonsocial or '').upper()} {(inscripto.nombres or '').upper()}".strip()

    story.append(fila1("Titular", titular_nombre))

    if inscripto:
        story.append(fila2(
            "Tipo Identif.Laboral", (inscripto.tipo_identificacion or "").upper(),
            "Nº",                   (inscripto.numero_identificacion or ""),
            w1=4.5*cm, w2=4.5*cm, w3=1.5*cm, w4=7.5*cm
        ))
        story.append(fila2(
            "Documento",            (inscripto.tipo_documento or "DNI").upper(),
            "Nº",                   (inscripto.numero_documento or ""),
            w1=4.5*cm, w2=4.5*cm, w3=1.5*cm, w4=7.5*cm
        ))
        calle_tit, nro_tit = _domicilio_titular(inscripto)
        story.append(fila2(
            "Domicilio",            f"{calle_tit} {nro_tit}".strip(),
            "Localidad",            (inscripto.localidad or "").upper(),
            w1=3*cm, w2=8*cm, w3=3*cm, w4=4*cm
        ))
        story.append(fila2(
            "C.Postal",             (inscripto.codigo_postal or ""),
            "Provincia",            (inscripto.provincia or "").upper(),
            w1=3*cm, w2=4*cm, w3=3.5*cm, w4=7.5*cm
        ))
        story.append(fila2(
            "Teléfono Particular",  (inscripto.telefono or ""),
            "Teléfono Móvil",       (inscripto.telefono_movil or ""),
            w1=4.5*cm, w2=5.5*cm, w3=3.5*cm, w4=4.5*cm
        ))
        if inscripto.correo:
            story.append(fila1("E-mail", inscripto.correo, bold_val=False))

    story.append(Spacer(1, 0.3*cm))
    story.append(HRFlowable(width="100%", thickness=0.4, color=GRIS, spaceAfter=6))

    story.append(fila1("Rubro", rubro_nombre))
    story.append(fila1("Anexos", anexos_str))

    story.append(Spacer(1, 0.3*cm))
    story.append(HRFlowable(width="100%", thickness=0.4, color=GRIS, spaceAfter=6))

    story.append(Paragraph(
        "<b>Observaciones</b>",
        ParagraphStyle("ot", fontName="Helvetica-Bold", fontSize=10, spaceAfter=4)
    ))
    obs_texto = (e.observaciones or "") if e else ""
    story.append(_caja_texto(obs_texto, altura=1.8*cm))

    story.append(Spacer(1, 0.5*cm))

    story.append(Paragraph(
        "Se extiende el presente Certificado en el Área de Alimentos de la Comuna de Fighiera.",
        ParagraphStyle("legal", fontName="Helvetica-Oblique", fontSize=10,
                       alignment=TA_CENTER, spaceAfter=4)
    ))
    story.append(Spacer(1, 0.2*cm))
    story.append(Paragraph(
        localidad_fecha,
        ParagraphStyle("fecha", fontName="Helvetica", fontSize=10,
                       alignment=TA_RIGHT, spaceAfter=12)
    ))

    story.append(Spacer(1, 1.2*cm))
    firmas_data = [[
        Paragraph(
            "." * 32 + "<br/><b>Uriel Casanovas</b><br/>Audito ASSAL",
            ParagraphStyle("firma", fontName="Helvetica", fontSize=9,
                           alignment=TA_CENTER, leading=14)
        ),
        Paragraph(
            "." * 32 + "<br/><b>Rodolfo A. Stangoni</b><br/>Presidente Comunal",
            ParagraphStyle("firma", fontName="Helvetica", fontSize=9,
                           alignment=TA_CENTER, leading=14)
        ),
    ]]
    story.append(Table(firmas_data, colWidths=[9*cm, 9*cm]))

    doc.build(story, onFirstPage=_pie_pagina, onLaterPages=_pie_pagina)
    return output_path


# ════════════════════════════════════════════════════════════════════════════
# DOCUMENTO 6: SOLICITUD DE INSCRIPCIÓN
# ════════════════════════════════════════════════════════════════════════════
def doc_solicitud_inscripcion(session, output_path: str, codigo_establecimiento: str):
    from database.models import Establecimiento
    e = session.query(Establecimiento).get(codigo_establecimiento.upper())
    if not e:
        raise ValueError(f"Establecimiento {codigo_establecimiento} no encontrado.")

    inscripto = e.inscripto
    nro_expediente = inscripto.codigo_inscripcion if inscripto else ""
    fecha_str = _fecha_larga_es()
    localidad_fecha = f"Fighiera, {fecha_str}"

    titular_nombre = ""
    titular_dni = ""
    if inscripto:
        titular_nombre = f"{(inscripto.apellido_razonsocial or '').upper()} {(inscripto.nombres or '').upper()}".strip()
        titular_dni = inscripto.numero_documento or ""

    domicilio_est = (e.domicilio_establecimiento or "").upper()
    numero_est    = e.numero_establecimiento or ""
    domicilio_tit, numero_tit = _domicilio_titular(inscripto)
    localidad_tit = (inscripto.localidad or "FIGHIERA").upper() if inscripto else "FIGHIERA"
    cp_tit        = str(inscripto.codigo_postal or "2126") if inscripto else "2126"
    prov_tit      = (inscripto.provincia or "SANTA FE").upper() if inscripto else "SANTA FE"

    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=2.5*cm, rightMargin=2.5*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )
    story = []

    _cabecera_institucional(story, "Solicitud de Inscripción", {})
    story.append(Spacer(1, 0.4*cm))

    story.append(Paragraph(
        localidad_fecha,
        ParagraphStyle("fecha", fontName="Helvetica", fontSize=11, alignment=TA_RIGHT)
    ))
    story.append(Paragraph(
        f"<b>Expediente Nº:   {nro_expediente}</b>",
        ParagraphStyle("exp", fontName="Helvetica-Bold", fontSize=11, alignment=TA_RIGHT, spaceAfter=10)
    ))

    story.append(Paragraph(
        "Al:<br/>Presidente Comunal<br/>Sr. Rodolfo Stangoni<br/>S &nbsp;&nbsp;&nbsp;&nbsp;&nbsp; / &nbsp;&nbsp;&nbsp;&nbsp;&nbsp; D",
        ParagraphStyle("dest", fontName="Helvetica", fontSize=11, leading=16, spaceAfter=14)
    ))

    story.append(Paragraph(
        "De mi mayor consideración:",
        ParagraphStyle("saludo", fontName="Helvetica", fontSize=11, spaceAfter=6)
    ))
    story.append(Paragraph(
        "&nbsp;" * 12 + "Me dirijo a Usted, a fin de solicitarle, la inscripción en el Área de Alimentos de "
        "la Comuna de Fighiera, del establecimiento cuyos datos se consignan a continuación:",
        ParagraphStyle("cuerpo", fontName="Helvetica", fontSize=11, leading=16,
                       spaceAfter=14, alignment=TA_LEFT)
    ))

    sty_lbl = ParagraphStyle("lbl", fontName="Helvetica", fontSize=11, leading=16)
    sty_val = ParagraphStyle("val", fontName="Helvetica-Bold", fontSize=11, leading=16)

    def fila_dato(label, valor):
        data = [[Paragraph(f"{label}:", sty_lbl), Paragraph(str(valor or ""), sty_val)]]
        t = Table(data, colWidths=[5.5*cm, 12.5*cm])
        t.setStyle(TableStyle([
            ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
            ("TOPPADDING", (0,0), (-1,-1), 2),
            ("BOTTOMPADDING", (0,0), (-1,-1), 2),
        ]))
        return t

    def fila_dos(lbl1, val1, lbl2, val2, w1=5.5*cm, w2=5*cm, w3=3*cm, w4=4.5*cm):
        # Etiqueta vacía = columna en blanco, sin el ":" suelto.
        etq = lambda t: Paragraph(f"{_xml(t)}:" if str(t or "").strip() else "", sty_lbl)
        data = [[etq(lbl1), Paragraph(_xml(val1), sty_val),
                 etq(lbl2), Paragraph(_xml(val2), sty_val)]]
        t = Table(data, colWidths=[w1, w2, w3, w4])
        t.setStyle(TableStyle([
            ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
            ("TOPPADDING", (0,0), (-1,-1), 2),
            ("BOTTOMPADDING", (0,0), (-1,-1), 2),
        ]))
        return t

    story.append(fila_dato("Código del Establecimiento", e.codigo_establecimiento))
    story.append(fila_dato("Nombre Establecimiento", (e.nombre_establecimiento or "").upper()))
    story.append(fila_dos("Calle", domicilio_est, "Nº", numero_est,
                          w1=2*cm, w2=8*cm, w3=1.5*cm, w4=6.5*cm))
    story.append(fila_dato("Apellido y Nombres del Titular", titular_nombre))
    story.append(fila_dos("Domicilio", domicilio_tit, "Nº", numero_tit,
                          w1=3*cm, w2=7*cm, w3=1.5*cm, w4=6.5*cm))
    story.append(fila_dos("Localidad", localidad_tit, "C.Postal", cp_tit,
                          w1=3*cm, w2=4*cm, w3=3.5*cm, w4=7.5*cm))
    story.append(fila_dos("", "", "Provincia", prov_tit,
                          w1=1*cm, w2=6*cm, w3=3.5*cm, w4=7.5*cm))

    story.append(Spacer(1, 0.8*cm))
    story.append(Paragraph(
        "Sin otro particular, lo saluda cordialmente.-",
        ParagraphStyle("cierre", fontName="Helvetica", fontSize=11, alignment=TA_CENTER, spaceAfter=20)
    ))

    story.append(Spacer(1, 1.5*cm))
    story.append(Paragraph(
        f"{'.' * 36}<br/><b>{titular_nombre}</b><br/>DNI {titular_dni}",
        ParagraphStyle("firma_sol", fontName="Helvetica", fontSize=10,
                       alignment=TA_RIGHT, leading=14)
    ))

    doc.build(story, onFirstPage=_pie_pagina, onLaterPages=_pie_pagina)
    return output_path


# ════════════════════════════════════════════════════════════════════════════
# DOCUMENTO 7: CERTIFICADO DE BAJA
# ════════════════════════════════════════════════════════════════════════════

def doc_certificado_baja(session, output_path: str, codigo_establecimiento: str):
    from database.models import Establecimiento, Anexo1, Anexo2, Anexo3
    from datetime import datetime

    e = session.query(Establecimiento).get(codigo_establecimiento.upper())
    if not e:
        raise ValueError(f"Establecimiento {codigo_establecimiento} no encontrado.")

    inscripto = e.inscripto
    rubro_nombre = e.rubro_rel.nombre if e.rubro_rel else ""

    def nombre_anexo(model, aid):
        if not aid:
            return None
        obj = session.query(model).get(aid)
        return obj.nombre if obj else None

    an1 = nombre_anexo(Anexo1, e.anexo1_id)
    an2 = nombre_anexo(Anexo2, e.anexo2_id)
    an3 = nombre_anexo(Anexo3, e.anexo3_id)
    anexos_str = ", ".join(a for a in [an1, an2, an3] if a) or "—"

    nro_expediente = inscripto.codigo_inscripcion if inscripto else ""
    fecha_str = _fecha_larga_es()
    localidad_fecha = f"Fighiera  {fecha_str}"

    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=2.5*cm, rightMargin=2.5*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )
    story = []

    _cabecera_institucional(story, "Certificado de Baja", {})
    story.append(Spacer(1, 0.3*cm))

    story.append(Paragraph(
        f"Expediente Nº  <b>{nro_expediente}</b>",
        ParagraphStyle("exp", fontName="Helvetica", fontSize=11,
                       alignment=TA_RIGHT)
    ))
    story.append(Spacer(1, 0.5*cm))

    def fila2(lbl1, val1, lbl2, val2, w1=4*cm, w2=7*cm, w3=3*cm, w4=4*cm):
        # Una etiqueta vacía se usa para dejar la columna en blanco: sin esta
        # guarda quedaba un ":" suelto en el formulario.
        etq = lambda t: Paragraph(f"{_xml(t)}:" if str(t or "").strip() else "",
                                  ParagraphStyle("l", fontName="Helvetica-Bold", fontSize=10))
        val = lambda v: Paragraph(_xml(v),
                                  ParagraphStyle("v", fontName="Helvetica", fontSize=10))
        data = [[etq(lbl1), val(val1), etq(lbl2), val(val2)]]
        t = Table(data, colWidths=[w1, w2, w3, w4])
        t.setStyle(TableStyle([
            ("VALIGN",        (0,0),(-1,-1), "MIDDLE"),
            ("TOPPADDING",    (0,0),(-1,-1), 3),
            ("BOTTOMPADDING", (0,0),(-1,-1), 3),
            ("LEFTPADDING",   (0,0),(-1,-1), 0),
            ("RIGHTPADDING",  (0,0),(-1,-1), 0),
        ]))
        return t

    def fila3(lbl1, val1, lbl2, val2, lbl3, val3, w1=2.2*cm, w2=3.8*cm, w3=1.8*cm, w4=1.5*cm, w5=2.2*cm, w6=4.5*cm):
        etq = lambda t: Paragraph(f"{_xml(t)}:" if str(t or "").strip() else "",
                                  ParagraphStyle("l", fontName="Helvetica-Bold", fontSize=10))
        val = lambda v: Paragraph(_xml(v),
                                  ParagraphStyle("v", fontName="Helvetica", fontSize=10))
        data = [[etq(lbl1), val(val1), etq(lbl2), val(val2), etq(lbl3), val(val3)]]
        t = Table(data, colWidths=[w1, w2, w3, w4, w5, w6])
        t.setStyle(TableStyle([
            ("VALIGN",        (0,0),(-1,-1), "MIDDLE"),
            ("TOPPADDING",    (0,0),(-1,-1), 3),
            ("BOTTOMPADDING", (0,0),(-1,-1), 3),
            ("LEFTPADDING",   (0,0),(-1,-1), 0),
            ("RIGHTPADDING",  (0,0),(-1,-1), 0),
        ]))
        return t

    def fila1(lbl, val, bold_val=True):
        # Sin la guarda, bold_val=False producía "<></>" y ReportLab imprimía
        # los signos < y > sueltos al lado del dato.
        cuerpo = _xml(val)
        if bold_val:
            cuerpo = f"<b>{cuerpo}</b>"
        return Paragraph(
            f"<b>{_xml(lbl)}:</b>  {cuerpo}",
            ParagraphStyle("f1", fontName="Helvetica", fontSize=10, leading=15,
                           spaceBefore=2, spaceAfter=2)
        )

    story.append(fila1("Código Establecimiento", e.codigo_establecimiento))
    story.append(fila1("Nombre Establecimiento", (e.nombre_establecimiento or "").upper()))
    story.append(fila1("Rubro", rubro_nombre))
    story.append(fila1("Anexos", anexos_str))

    story.append(Spacer(1, 0.3*cm))
    story.append(HRFlowable(width="100%", thickness=0.4, color=GRIS, spaceAfter=6))

    domicilio_est = (e.domicilio_establecimiento or "").upper()
    numero_est = e.numero_establecimiento or ""
    story.append(fila2(
        "Domicilio",  domicilio_est,
        "Nº",         numero_est,
        w1=3*cm, w2=8*cm, w3=1.5*cm, w4=3.5*cm
    ))
    story.append(fila1("Teléfono Comercial", e.telefono_establecimiento or ""))

    titular_nombre = ""
    if inscripto:
        titular_nombre = f"{(inscripto.apellido_razonsocial or '').upper()} {(inscripto.nombres or '').upper()}".strip()

    story.append(fila1("Titular", titular_nombre))

    if inscripto:
        story.append(fila2(
            "Documento",            (inscripto.tipo_documento or "DNI").upper(),
            "Nº",                   (inscripto.numero_documento or ""),
            w1=3*cm, w2=5*cm, w3=1.5*cm, w4=6.5*cm
        ))
        story.append(fila2(
            "Tipo Identif.Laboral", (inscripto.tipo_identificacion or "").upper(),
            "Nº",                   (inscripto.numero_identificacion or ""),
            w1=4.5*cm, w2=3.5*cm, w3=1.5*cm, w4=6.5*cm
        ))
        
        domicilio_tit, numero_tit = _domicilio_titular(inscripto)
        
        story.append(fila2(
            "Domicilio",            domicilio_tit,
            "Nº",                   numero_tit,
            w1=3*cm, w2=8*cm, w3=1.5*cm, w4=3.5*cm
        ))
        
        story.append(fila3(
            "Localidad",            (inscripto.localidad or "FIGHIERA").upper(),
            "C.Postal",             (inscripto.codigo_postal or "2126"),
            "Provincia",            (inscripto.provincia or "SANTA FE").upper(),
        ))
        
        story.append(fila2(
            "Teléfono Particular",  (inscripto.telefono or ""),
            "Teléfono Móvil",       (inscripto.telefono_movil or ""),
            w1=4.5*cm, w2=3.5*cm, w3=3.5*cm, w4=4.5*cm
        ))
        story.append(fila1("E-mail", inscripto.correo or ""))

    story.append(Spacer(1, 0.3*cm))
    story.append(HRFlowable(width="100%", thickness=0.4, color=GRIS, spaceAfter=6))

    story.append(Paragraph(
        "Se extiende el presente Certificado de BAJA en el Área de Alimentos de la Comuna de Fighiera.",
        ParagraphStyle("legal", fontName="Helvetica-Oblique", fontSize=10,
                       alignment=TA_LEFT, spaceAfter=4)
    ))

    story.append(Spacer(1, 0.3*cm))

    story.append(Paragraph(
        "<b>Observaciones:</b>",
        ParagraphStyle("ot", fontName="Helvetica-Bold", fontSize=10, spaceAfter=4)
    ))
    obs_texto = (e.observaciones or "") if e else ""
    story.append(_caja_texto(obs_texto, altura=1.8*cm))

    story.append(Spacer(1, 0.5*cm))

    story.append(Paragraph(
        localidad_fecha,
        ParagraphStyle("fecha", fontName="Helvetica", fontSize=10,
                       alignment=TA_LEFT, spaceAfter=12)
    ))

    story.append(Spacer(1, 1.2*cm))
    firmas_data = [[
        "",
        Paragraph(
            "." * 32 + "<br/><b>Uriel Casanovas</b><br/>Audito ASSAL",
            ParagraphStyle("firma", fontName="Helvetica", fontSize=9,
                           alignment=TA_CENTER, leading=14)
        ),
    ]]
    story.append(Table(firmas_data, colWidths=[9*cm, 7*cm]))

    doc.build(story, onFirstPage=_pie_pagina, onLaterPages=_pie_pagina)
    return output_path


# ════════════════════════════════════════════════════════════════════════════
# DOCUMENTO 8: SOLICITUD DE BAJA
# ════════════════════════════════════════════════════════════════════════════

def doc_solicitud_baja(session, output_path: str, codigo_establecimiento: str,
                       solicitud_id: int = None):
    from database.models import (Establecimiento, Anexo1, Anexo2, Anexo3,
                                 SolicitudBaja)

    e = session.query(Establecimiento).get(codigo_establecimiento.upper())
    if not e:
        raise ValueError(f"Establecimiento {codigo_establecimiento} no encontrado.")

    inscripto = e.inscripto
    rubro_nombre = e.rubro_rel.nombre if e.rubro_rel else ""

    def nombre_anexo(model, aid):
        if not aid:
            return None
        obj = session.query(model).get(aid)
        return obj.nombre if obj else None

    an1 = nombre_anexo(Anexo1, e.anexo1_id)
    an2 = nombre_anexo(Anexo2, e.anexo2_id)
    an3 = nombre_anexo(Anexo3, e.anexo3_id)
    anexos_str = ", ".join(a for a in [an1, an2, an3] if a) or "—"

    # Qué se pide dar de baja. Sale de las solicitudes EN ESPERA: con
    # solicitud_id se imprime una sola, si no se listan todas las pendientes.
    # Sin ninguna cargada, el renglón queda en blanco para llenarlo a mano.
    pendientes = [sb for sb in e.solicitudes_baja
                  if sb.estado == SolicitudBaja.EN_ESPERA]
    if solicitud_id:
        pendientes = [sb for sb in pendientes if sb.id == solicitud_id] or [
            sb for sb in e.solicitudes_baja if sb.id == solicitud_id]
    etiquetas = {"negocio": "Negocio completo", "rubro": "Rubro principal",
                 "anexo1": "Anexo 1", "anexo2": "Anexo 2", "anexo3": "Anexo 3"}
    # Sin importe: la solicitud dice qué se da de baja, no cuánto vale.
    detalle_baja = "; ".join(
        f"{etiquetas.get(sb.alcance, sb.alcance)}: {(sb.rubro_nombre or '').upper()}"
        for sb in pendientes)
    solo_negocio = bool(pendientes) and all(sb.es_negocio for sb in pendientes)
    objeto = ("la baja del negocio" if (solo_negocio or not pendientes)
              else "la baja de lo que se detalla más abajo, del negocio")

    nro_expediente = inscripto.codigo_inscripcion if inscripto else ""
    fecha_str = _fecha_larga_es(pendientes[0].fecha_solicitud if pendientes else None)
    localidad_fecha = f"Fighiera  {fecha_str}"

    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=2.5*cm, rightMargin=2.5*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )
    story = []

    _cabecera_institucional(story, "Solicitud de Baja", {})
    story.append(Spacer(1, 0.4*cm))

    story.append(Paragraph(
        localidad_fecha,
        ParagraphStyle("fecha", fontName="Helvetica", fontSize=11, alignment=TA_RIGHT)
    ))
    story.append(Paragraph(
        f"<b>Expediente Nº:   {nro_expediente}</b>",
        ParagraphStyle("exp", fontName="Helvetica-Bold", fontSize=11, alignment=TA_RIGHT, spaceAfter=10)
    ))

    story.append(Paragraph(
        "Al:<br/>Área de Alimentos<br/>Sr. Uriel Casanovas<br/>S &nbsp;&nbsp;&nbsp;&nbsp;&nbsp; / &nbsp;&nbsp;&nbsp;&nbsp;&nbsp; D",
        ParagraphStyle("dest", fontName="Helvetica", fontSize=11, leading=16, spaceAfter=14)
    ))

    story.append(Paragraph(
        "&nbsp;" * 12 + "De acuerdo a lo establecido por las disposiciones vigentes, solicito del Señor Director del "
        f"Área de Alimentos comunal, {objeto} cuyos datos se consignan a continuación:",
        ParagraphStyle("cuerpo", fontName="Helvetica", fontSize=11, leading=16,
                       spaceAfter=14, alignment=TA_LEFT)
    ))

    def fila2(lbl1, val1, lbl2, val2, w1=4*cm, w2=7*cm, w3=3*cm, w4=4*cm):
        # Una etiqueta vacía se usa para dejar la columna en blanco: sin esta
        # guarda quedaba un ":" suelto en el formulario.
        etq = lambda t: Paragraph(f"{_xml(t)}:" if str(t or "").strip() else "",
                                  ParagraphStyle("l", fontName="Helvetica-Bold", fontSize=10))
        val = lambda v: Paragraph(_xml(v),
                                  ParagraphStyle("v", fontName="Helvetica", fontSize=10))
        data = [[etq(lbl1), val(val1), etq(lbl2), val(val2)]]
        t = Table(data, colWidths=[w1, w2, w3, w4])
        t.setStyle(TableStyle([
            ("VALIGN",        (0,0),(-1,-1), "MIDDLE"),
            ("TOPPADDING",    (0,0),(-1,-1), 3),
            ("BOTTOMPADDING", (0,0),(-1,-1), 3),
            ("LEFTPADDING",   (0,0),(-1,-1), 0),
            ("RIGHTPADDING",  (0,0),(-1,-1), 0),
        ]))
        return t

    def fila3(lbl1, val1, lbl2, val2, lbl3, val3, w1=2.2*cm, w2=3.8*cm, w3=1.8*cm, w4=1.5*cm, w5=2.2*cm, w6=4.5*cm):
        etq = lambda t: Paragraph(f"{_xml(t)}:" if str(t or "").strip() else "",
                                  ParagraphStyle("l", fontName="Helvetica-Bold", fontSize=10))
        val = lambda v: Paragraph(_xml(v),
                                  ParagraphStyle("v", fontName="Helvetica", fontSize=10))
        data = [[etq(lbl1), val(val1), etq(lbl2), val(val2), etq(lbl3), val(val3)]]
        t = Table(data, colWidths=[w1, w2, w3, w4, w5, w6])
        t.setStyle(TableStyle([
            ("VALIGN",        (0,0),(-1,-1), "MIDDLE"),
            ("TOPPADDING",    (0,0),(-1,-1), 3),
            ("BOTTOMPADDING", (0,0),(-1,-1), 3),
            ("LEFTPADDING",   (0,0),(-1,-1), 0),
            ("RIGHTPADDING",  (0,0),(-1,-1), 0),
        ]))
        return t

    def fila1(lbl, val, bold_val=True):
        # Sin la guarda, bold_val=False producía "<></>" y ReportLab imprimía
        # los signos < y > sueltos al lado del dato.
        cuerpo = _xml(val)
        if bold_val:
            cuerpo = f"<b>{cuerpo}</b>"
        return Paragraph(
            f"<b>{_xml(lbl)}:</b>  {cuerpo}",
            ParagraphStyle("f1", fontName="Helvetica", fontSize=10, leading=15,
                           spaceBefore=2, spaceAfter=2)
        )

    story.append(fila1("Código Establecimiento", e.codigo_establecimiento))
    story.append(fila1("Nombre Establecimiento", (e.nombre_establecimiento or "").upper()))

    domicilio_est = (e.domicilio_establecimiento or "").upper()
    numero_est = e.numero_establecimiento or ""
    story.append(fila2(
        "Domicilio",  domicilio_est,
        "Nº",         numero_est,
        w1=3*cm, w2=8*cm, w3=1.5*cm, w4=3.5*cm
    ))
    story.append(fila1("Rubro", rubro_nombre))
    story.append(fila1("Anexos", anexos_str))
    story.append(Spacer(1, 0.3*cm))
    story.append(fila1("Se solicita la baja de", detalle_baja))
    story.append(Spacer(1, 0.5*cm))

    titular_nombre = ""
    if inscripto:
        titular_nombre = f"{(inscripto.apellido_razonsocial or '').upper()} {(inscripto.nombres or '').upper()}".strip()

    story.append(fila1("Titular", titular_nombre))

    if inscripto:
        story.append(fila2(
            "Tipo Identif.Laboral", (inscripto.tipo_identificacion or "").upper(),
            "Nº",                   (inscripto.numero_identificacion or ""),
            w1=4.5*cm, w2=3.5*cm, w3=1.5*cm, w4=6.5*cm
        ))

        domicilio_tit, numero_tit = _domicilio_titular(inscripto)

        story.append(fila2(
            "Domicilio",            domicilio_tit,
            "Nº",                   numero_tit,
            w1=3*cm, w2=8*cm, w3=1.5*cm, w4=3.5*cm
        ))

        story.append(fila3(
            "Localidad",            (inscripto.localidad or "FIGHIERA").upper(),
            "C.Postal",             (inscripto.codigo_postal or "2126"),
            "Provincia",            (inscripto.provincia or "SANTA FE").upper(),
        ))

        story.append(fila2(
            "Teléfono Particular",  (inscripto.telefono or ""),
            "Teléfono Móvil",       (inscripto.telefono_movil or ""),
            w1=4.5*cm, w2=3.5*cm, w3=3.5*cm, w4=4.5*cm
        ))
        story.append(fila1("E-mail", inscripto.correo or ""))

    story.append(Spacer(1, 0.8*cm))
    story.append(Paragraph(
        "Sin otro particular, lo saluda cordialmente.-",
        ParagraphStyle("cierre", fontName="Helvetica", fontSize=11, alignment=TA_CENTER, spaceAfter=20)
    ))

    story.append(Spacer(1, 1.5*cm))

    firmas_data = [
        ["", Paragraph("." * 36 + "<br/><b>Firma</b>", ParagraphStyle("f", fontName="Helvetica", fontSize=10, alignment=TA_CENTER, leading=14))],
        ["", Paragraph("<br/>" + "." * 36 + "<br/><b>Aclaración</b>", ParagraphStyle("f", fontName="Helvetica", fontSize=10, alignment=TA_CENTER, leading=14))]
    ]
    story.append(Table(firmas_data, colWidths=[9*cm, 7*cm]))

    doc.build(story, onFirstPage=_pie_pagina, onLaterPages=_pie_pagina)
    return output_path


# ════════════════════════════════════════════════════════════════════════════
# DOCUMENTO 9: CERTIFICADO DE BAJA DE RUBRO
# ════════════════════════════════════════════════════════════════════════════

def doc_baja_rubro(session, output_path: str, codigo_establecimiento: str,
                   rubro_nombre: str = None, solicitud_id: int = None):
    """Certificado de baja de un rubro, un anexo o el negocio completo.

    Con ``solicitud_id`` toma los datos de la solicitud resuelta —nombre e
    importe tal como estaban al pedir la baja, más el número y la fecha del
    acta multifunción—, así el certificado se puede reimprimir años después sin
    que lo altere un cambio posterior del catálogo. ``rubro_nombre`` queda sólo
    para las bajas viejas, anteriores a que se llevara registro.
    """
    from database.models import Establecimiento, SolicitudBaja

    e = session.query(Establecimiento).get(codigo_establecimiento.upper())
    if not e:
        raise ValueError(f"Establecimiento {codigo_establecimiento} no encontrado.")

    baja = session.query(SolicitudBaja).get(solicitud_id) if solicitud_id else None
    if baja and baja.codigo_establecimiento != e.codigo_establecimiento:
        raise ValueError("La solicitud no pertenece a ese establecimiento.")
    if baja:
        rubro_nombre = baja.rubro_nombre
    elif not rubro_nombre:
        raise ValueError("Hay que indicar el rubro o la solicitud a certificar.")

    inscripto = e.inscripto

    nro_expediente = inscripto.codigo_inscripcion if inscripto else ""
    fecha_baja = baja.fecha_baja if baja else None
    fecha_str = _fecha_larga_es(fecha_baja)
    localidad_fecha = f"Fighiera  {fecha_str}"

    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=2.5*cm, rightMargin=2.5*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )
    story = []

    _cabecera_institucional(
        story,
        "Certificado de Baja del Establecimiento" if (baja and baja.es_negocio)
        else "Certificado de Baja de Rubro",
        {})
    story.append(Spacer(1, 0.3*cm))

    story.append(Paragraph(
        f"Expediente Nº  <b>{nro_expediente}</b>",
        ParagraphStyle("exp", fontName="Helvetica", fontSize=11,
                       alignment=TA_RIGHT)
    ))
    story.append(Spacer(1, 0.5*cm))

    def fila2(lbl1, val1, lbl2, val2, w1=4*cm, w2=7*cm, w3=3*cm, w4=4*cm):
        # Una etiqueta vacía se usa para dejar la columna en blanco: sin esta
        # guarda quedaba un ":" suelto en el formulario.
        etq = lambda t: Paragraph(f"{_xml(t)}:" if str(t or "").strip() else "",
                                  ParagraphStyle("l", fontName="Helvetica-Bold", fontSize=10))
        val = lambda v: Paragraph(_xml(v),
                                  ParagraphStyle("v", fontName="Helvetica", fontSize=10))
        data = [[etq(lbl1), val(val1), etq(lbl2), val(val2)]]
        t = Table(data, colWidths=[w1, w2, w3, w4])
        t.setStyle(TableStyle([
            ("VALIGN",        (0,0),(-1,-1), "MIDDLE"),
            ("TOPPADDING",    (0,0),(-1,-1), 3),
            ("BOTTOMPADDING", (0,0),(-1,-1), 3),
            ("LEFTPADDING",   (0,0),(-1,-1), 0),
            ("RIGHTPADDING",  (0,0),(-1,-1), 0),
        ]))
        return t

    def fila3(lbl1, val1, lbl2, val2, lbl3, val3, w1=2.2*cm, w2=3.8*cm, w3=1.8*cm, w4=1.5*cm, w5=2.2*cm, w6=4.5*cm):
        etq = lambda t: Paragraph(f"{_xml(t)}:" if str(t or "").strip() else "",
                                  ParagraphStyle("l", fontName="Helvetica-Bold", fontSize=10))
        val = lambda v: Paragraph(_xml(v),
                                  ParagraphStyle("v", fontName="Helvetica", fontSize=10))
        data = [[etq(lbl1), val(val1), etq(lbl2), val(val2), etq(lbl3), val(val3)]]
        t = Table(data, colWidths=[w1, w2, w3, w4, w5, w6])
        t.setStyle(TableStyle([
            ("VALIGN",        (0,0),(-1,-1), "MIDDLE"),
            ("TOPPADDING",    (0,0),(-1,-1), 3),
            ("BOTTOMPADDING", (0,0),(-1,-1), 3),
            ("LEFTPADDING",   (0,0),(-1,-1), 0),
            ("RIGHTPADDING",  (0,0),(-1,-1), 0),
        ]))
        return t

    def fila1(lbl, val, bold_val=True):
        # Sin la guarda, bold_val=False producía "<></>" y ReportLab imprimía
        # los signos < y > sueltos al lado del dato.
        cuerpo = _xml(val)
        if bold_val:
            cuerpo = f"<b>{cuerpo}</b>"
        return Paragraph(
            f"<b>{_xml(lbl)}:</b>  {cuerpo}",
            ParagraphStyle("f1", fontName="Helvetica", fontSize=10, leading=15,
                           spaceBefore=2, spaceAfter=2)
        )

    story.append(fila1("Código Establecimiento", e.codigo_establecimiento))
    story.append(fila1("Nombre Establecimiento", (e.nombre_establecimiento or "").upper()))
    
    etiquetas = {"negocio": "Negocio completo", "rubro": "Rubro principal",
                 "anexo1": "Anexo 1", "anexo2": "Anexo 2", "anexo3": "Anexo 3"}
    story.append(fila1(
        "Negocio dado de baja" if (baja and baja.es_negocio) else "Rubro dado de baja",
        (rubro_nombre or "").upper()))
    if baja:
        story.append(fila2(
            "Alcance de la baja", etiquetas.get(baja.alcance, baja.alcance or ""),
            "Fecha de baja",      _fmt_fecha(baja.fecha_baja),
            w1=4.5*cm, w2=4.5*cm, w3=3*cm, w4=6*cm
        ))
        story.append(fila2(
            "Acta multifunción Nº", baja.acta_numero or "—",
            "Solicitud del",        _fmt_fecha(baja.fecha_solicitud),
            w1=4.5*cm, w2=4.5*cm, w3=3*cm, w4=6*cm
        ))
        story.append(fila1("Importe que tenía asignado",
                           _fmt_moneda(baja.monto or 0.0)))
        if baja.motivo:
            story.append(fila1("Motivo", baja.motivo, bold_val=False))
        if baja.resolucion_obs:
            story.append(fila1("Observaciones del acta", baja.resolucion_obs,
                               bold_val=False))

    story.append(Spacer(1, 0.3*cm))
    story.append(HRFlowable(width="100%", thickness=0.4, color=GRIS, spaceAfter=6))

    domicilio_est = (e.domicilio_establecimiento or "").upper()
    numero_est = e.numero_establecimiento or ""
    story.append(fila2(
        "Domicilio",  domicilio_est,
        "Nº",         numero_est,
        w1=3*cm, w2=8*cm, w3=1.5*cm, w4=3.5*cm
    ))
    story.append(fila1("Teléfono Comercial", e.telefono_establecimiento or ""))

    titular_nombre = ""
    if inscripto:
        titular_nombre = f"{(inscripto.apellido_razonsocial or '').upper()} {(inscripto.nombres or '').upper()}".strip()

    story.append(fila1("Titular", titular_nombre))

    if inscripto:
        story.append(fila2(
            "Documento",            (inscripto.tipo_documento or "DNI").upper(),
            "Nº",                   (inscripto.numero_documento or ""),
            w1=3*cm, w2=5*cm, w3=1.5*cm, w4=6.5*cm
        ))
        story.append(fila2(
            "Tipo Identif.Laboral", (inscripto.tipo_identificacion or "").upper(),
            "Nº",                   (inscripto.numero_identificacion or ""),
            w1=4.5*cm, w2=3.5*cm, w3=1.5*cm, w4=6.5*cm
        ))
        
        domicilio_tit, numero_tit = _domicilio_titular(inscripto)
        
        story.append(fila2(
            "Domicilio",            domicilio_tit,
            "Nº",                   numero_tit,
            w1=3*cm, w2=8*cm, w3=1.5*cm, w4=3.5*cm
        ))
        
        story.append(fila3(
            "Localidad",            (inscripto.localidad or "FIGHIERA").upper(),
            "C.Postal",             (inscripto.codigo_postal or "2126"),
            "Provincia",            (inscripto.provincia or "SANTA FE").upper(),
        ))
        
        story.append(fila2(
            "Teléfono Particular",  (inscripto.telefono or ""),
            "Teléfono Móvil",       (inscripto.telefono_movil or ""),
            w1=4.5*cm, w2=3.5*cm, w3=3.5*cm, w4=4.5*cm
        ))
        story.append(fila1("E-mail", inscripto.correo or ""))

    story.append(Spacer(1, 0.3*cm))
    story.append(HRFlowable(width="100%", thickness=0.4, color=GRIS, spaceAfter=6))

    story.append(Paragraph(
        f"Se extiende el presente Certificado de BAJA para el rubro <b>{(rubro_nombre or '').upper()}</b> "
        f"en el Área de Alimentos de la Comuna de Fighiera. Se deja constancia de que a partir del día de la fecha "
        f"se registra la BAJA del rubro mencionado en el establecimiento. El titular mantiene la obligación de "
        f"abonar toda deuda devengada con anterioridad a la firma del presente certificado para dicho rubro.",
        ParagraphStyle("legal", fontName="Helvetica-Oblique", fontSize=10,
                       alignment=TA_LEFT, leading=14, spaceAfter=4)
    ))

    story.append(Spacer(1, 0.3*cm))

    story.append(Paragraph(
        "<b>Observaciones:</b>",
        ParagraphStyle("ot", fontName="Helvetica-Bold", fontSize=10, spaceAfter=4)
    ))
    obs_texto = (e.observaciones or "") if e else ""
    story.append(_caja_texto(obs_texto, altura=1.8*cm))

    story.append(Spacer(1, 0.5*cm))

    story.append(Paragraph(
        localidad_fecha,
        ParagraphStyle("fecha", fontName="Helvetica", fontSize=10,
                       alignment=TA_LEFT, spaceAfter=12)
    ))

    story.append(Spacer(1, 1.2*cm))
    firmas_data = [[
        Paragraph(
            "." * 32 + f"<br/><b>{titular_nombre}</b><br/>Firma Titular",
            ParagraphStyle("firma", fontName="Helvetica", fontSize=9,
                           alignment=TA_CENTER, leading=14)
        ),
        Paragraph(
            "." * 32 + "<br/><b>Uriel Casanovas</b><br/>Audito ASSAL",
            ParagraphStyle("firma", fontName="Helvetica", fontSize=9,
                           alignment=TA_CENTER, leading=14)
        ),
    ]]
    story.append(Table(firmas_data, colWidths=[9*cm, 9*cm]))

    doc.build(story, onFirstPage=_pie_pagina, onLaterPages=_pie_pagina)
    return output_path
