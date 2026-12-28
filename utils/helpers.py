"""Helpers compartidos: fechas y formatos (espejo de utils/ui_helpers.py de escritorio)."""
from datetime import datetime


def parse_date_str(s):
    """Acepta dd/mm/aaaa o aaaa-mm-dd (input type=date). Devuelve datetime o None."""
    if not s:
        return None
    s = str(s).strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def format_date(dt):
    if not dt:
        return ""
    return dt.strftime("%d/%m/%Y")


def iso_date(dt):
    """Para inputs type=date."""
    if not dt:
        return ""
    return dt.strftime("%Y-%m-%d")


def parse_float_str(s):
    if s is None or str(s).strip() == "":
        return 0.0
    try:
        return float(str(s).replace("$", "").replace(" ", "").replace(",", "."))
    except ValueError:
        return 0.0
