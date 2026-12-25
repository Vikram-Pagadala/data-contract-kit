"""Validate CSV datasets against explicit JSON contracts and compare revisions."""
import argparse
import csv
import datetime as dt
import decimal
import json
from pathlib import Path
import re
import sys

TYPES = {"string", "integer", "decimal", "boolean", "date"}


def parse_value(raw, kind):
    """Strict per-type parsing; strings are preserved without whitespace trimming."""
    if kind == "string":
        return raw
    if kind == "integer":
        if not re.fullmatch(r"[+-]?[0-9]+", raw):
            raise ValueError("expected integer")
        return int(raw)
    if kind == "decimal":
        if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", raw):
            raise ValueError("expected finite decimal")
        return decimal.Decimal(raw)
    if kind == "boolean":
        if raw not in ("true", "false"):
            raise ValueError("expected true or false")
        return raw == "true"
    if kind == "date":
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw):
            raise ValueError("expected YYYY-MM-DD")
        return dt.date.fromisoformat(raw)
    raise ValueError("unknown type")


def load_contract(path):
    with open(path, encoding="utf-8") as stream:
        doc = json.load(stream)
    if not isinstance(doc, dict) or set(doc) - {"name", "columns", "allow_extra_columns"}:
        raise ValueError("contract must contain name, columns and optional allow_extra_columns only")
    if not isinstance(doc.get("name"), str) or not doc["name"].strip():
        raise ValueError("contract requires a non-empty name")
    cols = doc.get("columns")
    if not isinstance(cols, list) or not cols:
        raise ValueError("columns must be a non-empty array")
    if type(doc.get("allow_extra_columns", False)) is not bool:
        raise ValueError("allow_extra_columns must be boolean")
    doc.setdefault("allow_extra_columns", False)
    names = set()
    for col in cols:
        if not isinstance(col, dict) or set(col) - {"name", "type", "nullable", "unique", "allowed"}:
            raise ValueError("invalid column declaration")
        name = col.get("name")
        if not isinstance(name, str) or not name.strip() or name in names:
            raise ValueError("column names must be non-empty and unique")
        names.add(name)
        if not isinstance(col.get("type"), str) or col["type"] not in TYPES:
            raise ValueError(f"{name}: unsupported type")
        for prop in ("nullable", "unique"):
            if type(col.get(prop, False)) is not bool:
                raise ValueError(f"{name}: {prop} must be boolean")
            col.setdefault(prop, False)
        if "allowed" in col:
            vals = col["allowed"]
            if not isinstance(vals, list) or not vals or not all(isinstance(v, str) and v != "" for v in vals):
                raise ValueError(f"{name}: allowed must be a non-empty array of non-empty CSV strings")
            parsed = [parse_value(v, col["type"]) for v in vals]
            if len(set(parsed)) != len(parsed):
                raise ValueError(f"{name}: duplicate allowed values")
    return doc


def validate(doc, path, max_errors=100):
    errors = []
    total = 0
    rows = 0

    def error(row, column, detail):
        nonlocal total
        total += 1
        if len(errors) < max_errors:
            errors.append({"row": row, "column": column, "message": detail})

    columns = {c["name"]: c for c in doc["columns"]}
    seen = {n: set() for n, c in columns.items() if c["unique"]}
    allowed = {n: {parse_value(v, c["type"]) for v in c["allowed"]}
               for n, c in columns.items() if "allowed" in c}
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, None)
        if not header:
            error(1, None, "missing header")
        else:
            if len(header) != len(set(header)) or "" in header:
                error(1, None, "duplicate or empty header names")
            for name in sorted(columns.keys() - set(header)):
                error(1, name, "missing required header")
            if not doc["allow_extra_columns"]:
                for name in sorted(set(header) - columns.keys()):
                    error(1, name, "unexpected header")
            # Header errors preclude safe field mapping, but report all of them.
            if total == 0:
                for row_number, row in enumerate(reader, 2):
                    rows += 1
                    if len(row) != len(header):
                        error(row_number, None, "row width differs from header")
                        continue
                    for name, raw in zip(header, row):
                        if name not in columns:
                            continue
                        col = columns[name]
                        if raw == "":
                            if not col["nullable"]:
                                error(row_number, name, "null is not allowed")
                            continue
                        try:
                            value = parse_value(raw, col["type"])
                        except (ValueError, decimal.InvalidOperation):
                            error(row_number, name, f"invalid {col['type']}")
                            continue
                        if name in allowed and value not in allowed[name]:
                            error(row_number, name, "not in allowed values")
                        if name in seen:
                            if value in seen[name]:
                                error(row_number, name, "duplicate value")
                            seen[name].add(value)
    return {"contract": doc["name"], "rows_checked": rows, "valid": total == 0,
            "error_count": total, "errors": errors, "truncated": total > len(errors)}


def drift(old, new):
    """Assess compatibility of existing producer files against the new contract."""
    changes = []

    def add(name, severity, message):
        changes.append({"column": name, "severity": severity, "message": message})

    a = {c["name"]: c for c in old["columns"]}
    b = {c["name"]: c for c in new["columns"]}
    for name in sorted(a.keys() - b.keys()):
        add(name, "breaking" if not new["allow_extra_columns"] else "additive",
            "removed column; existing files may still contain it")
    for name in sorted(b.keys() - a.keys()):
        add(name, "breaking", "added required header (even nullable columns require a header)")
    if old["allow_extra_columns"] and not new["allow_extra_columns"]:
        add(None, "breaking", "extra columns are now forbidden")
    elif not old["allow_extra_columns"] and new["allow_extra_columns"]:
        add(None, "additive", "extra columns are now permitted")
    for name in sorted(a.keys() & b.keys()):
        x, y = a[name], b[name]
        if x["type"] != y["type"]:
            add(name, "breaking", "column type changed")
            continue
        for prop in ("nullable", "unique"):
            if x[prop] != y[prop]:
                tighter = (not y[prop]) if prop == "nullable" else y[prop]
                add(name, "breaking" if tighter else "additive", f"{prop}: {x[prop]} -> {y[prop]}")
        xs = {parse_value(v, x["type"]) for v in x["allowed"]} if "allowed" in x else None
        ys = {parse_value(v, y["type"]) for v in y["allowed"]} if "allowed" in y else None
        if xs != ys:
            if ys is None or (xs is not None and xs <= ys):
                add(name, "additive", "allowed values expanded")
            else:
                add(name, "breaking", "allowed values restricted or replaced")
    return {"compatible": not any(c["severity"] == "breaking" for c in changes), "changes": changes}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("validate")
    check.add_argument("contract")
    check.add_argument("csv")
    check.add_argument("--max-errors", type=int, default=100)
    diff = sub.add_parser("diff")
    diff.add_argument("old")
    diff.add_argument("new")
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            if args.max_errors < 1:
                raise ValueError("--max-errors must be positive")
            report = validate(load_contract(args.contract), args.csv, args.max_errors)
            ok = report["valid"]
        else:
            report = drift(load_contract(args.old), load_contract(args.new))
            ok = report["compatible"]
        print(json.dumps(report, indent=2))
        return 0 if ok else 1
    except (OSError, UnicodeError, ValueError, csv.Error, decimal.InvalidOperation) as exc:
        print(f"contractkit: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
