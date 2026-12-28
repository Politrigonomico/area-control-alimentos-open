"""Compare Access rate inputs/rules with the web SQLite database.

This is read-only and intentionally reports differences instead of changing
catalogs, establishment amounts, or already-issued debts.  It is the review
step before a rate synchronization that could change future receivables.
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import unicodedata
from collections import defaultdict
from datetime import datetime
from pathlib import Path


CATALOGS = ("RUBROS", "ANEXO1", "ANEXO2", "ANEXO3")
PRICE_FIELDS = (
    ("rubro_id", "monto", "Rubro", "Monto"),
    ("anexo1_id", "monto1", "Anexo1", "Monto1"),
    ("anexo2_id", "monto2", "Anexo2", "Monto2"),
    ("anexo3_id", "monto3", "Anexo3", "Monto3"),
)


def clean_code(value: str | None) -> str:
    return (value or "").strip().upper()


def resolve_code(value: str | None, target_codes) -> str:
    code = clean_code(value)
    if code in target_codes:
        return code
    if code.isdigit():
        candidate = f"EST{int(code):03d}"
        if candidate in target_codes:
            return candidate
    return code


def decimal(value: str | None) -> float:
    return float((value or "0").strip().replace(".", "").replace(",", ".") or 0)


def integer(value: str | None) -> int | None:
    text = (value or "").strip()
    if not text:
        return None
    return int(float(text))


def header_key(value: str) -> str:
    text = unicodedata.normalize("NFKD", value or "")
    return "".join(ch for ch in text if not unicodedata.combining(ch)).lower()


def source_rows(source: Path, table: str) -> list[dict[str, str]]:
    with (source / f"{table}.csv").open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def audit(source: Path, target: sqlite3.Connection) -> dict:
    result: dict = {
        "access_rule": {
            "importe_emision": "Monto + Monto1 + Monto2 + Monto3",
            "filtro_emision": "ESTABLECIMIENTOS.Baja = False",
            "interes": "DateDiff(\"m\", Vencimiento, Now()) * 3%",
        },
        "catalogs": [],
        "establishments": {"source": 0, "target": 0, "component_differences": []},
        "current_emission_debt_differences": [],
    }

    for source_table in CATALOGS:
        target_table = source_table.lower()
        current = {
            row[0]: (row[1] or "", float(row[2] or 0))
            for row in target.execute(f"SELECT id_rubro, nombre, valor FROM {target_table}")
        }
        missing, differences = [], []
        for row in source_rows(source, source_table):
            rid = int(float(row["Id_Rubro"]))
            expected = ((row["RUBRO"] or "").strip(), decimal(row["VALOR"]))
            if rid not in current:
                missing.append(rid)
            elif expected[0] != current[rid][0].strip() or abs(expected[1] - current[rid][1]) > 1e-6:
                differences.append({"id": rid, "access": expected, "web": current[rid]})
        result["catalogs"].append({
            "table": target_table,
            "missing_ids": missing,
            "differences": differences,
        })

    target_establishments = {
        clean_code(row[0]): row
        for row in target.execute(
            "SELECT codigo_establecimiento, rubro_id, monto, anexo1_id, monto1, "
            "anexo2_id, monto2, anexo3_id, monto3 FROM establecimientos"
        )
        if clean_code(row[0])
    }
    source_establishments = {
        resolve_code(row.get("CODIGO_ESTABLECIMIENTO"), target_establishments): row
        for row in source_rows(source, "ESTABLECIMIENTOS")
        if clean_code(row.get("CODIGO_ESTABLECIMIENTO"))
    }
    component_differences = []
    for code, source_row in source_establishments.items():
        target_row = target_establishments.get(code)
        if not target_row:
            continue
        changes = {}
        for target_id, target_amount, source_id, source_amount in PRICE_FIELDS:
            expected_id = integer(source_row.get(source_id))
            expected_amount = decimal(source_row.get(source_amount))
            actual_id = target_row[{"rubro_id": 1, "anexo1_id": 3, "anexo2_id": 5, "anexo3_id": 7}[target_id]]
            actual_amount = float(target_row[{"monto": 2, "monto1": 4, "monto2": 6, "monto3": 8}[target_amount]] or 0)
            if expected_id != actual_id or abs(expected_amount - actual_amount) > 1e-6:
                changes[target_id] = {
                    "access_id": expected_id, "web_id": actual_id,
                    "access_monto": expected_amount, "web_monto": actual_amount,
                }
        if changes:
            component_differences.append({"codigo": code, "changes": changes})
    result["establishments"] = {
        "source": len(source_establishments),
        "target": len(target_establishments),
        "component_differences": component_differences,
    }

    # Compare the most recent Access emission present in both databases.  Paid
    # rows are reported too, but never changed by this audit.
    access_debts = defaultdict(list)
    rows = source_rows(source, "DEUDAS")
    year_name = next(name for name in rows[0] if header_key(name) == "ano")
    target_debt_codes = {
        clean_code(row[0]) for row in target.execute(
            "SELECT DISTINCT codigo_establecimiento FROM deudas"
        ) if clean_code(row[0])
    }
    for row in rows:
        code = resolve_code(row.get("Codigo_establecimiento"), target_debt_codes)
        if row.get("Periodo") == "1" and row.get(year_name) == "2026" and code:
            access_debts[code].append({
                "importe": decimal(row.get("Importe")),
                "pago": (row.get("Pago") or "").strip().lower() in {"true", "-1", "yes", "si", "sí"},
            })
    web_debts = defaultdict(list)
    for code, importe, pago in target.execute(
        "SELECT codigo_establecimiento, importe, pago FROM deudas WHERE periodo = 1 AND anio = 2026"
    ):
        if clean_code(code):
            web_debts[clean_code(code)].append({"importe": float(importe or 0), "pago": bool(pago)})
    for code in sorted(set(access_debts) & set(web_debts)):
        access_amount = sorted(round(item["importe"], 4) for item in access_debts[code])
        web_amount = sorted(round(item["importe"], 4) for item in web_debts[code])
        if access_amount != web_amount:
            result["current_emission_debt_differences"].append({
                "codigo": code, "access": access_debts[code], "web": web_debts[code],
            })
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    connection = sqlite3.connect(args.target)
    try:
        report = audit(args.source, connection)
    finally:
        connection.close()
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    print(encoded)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(encoded, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
