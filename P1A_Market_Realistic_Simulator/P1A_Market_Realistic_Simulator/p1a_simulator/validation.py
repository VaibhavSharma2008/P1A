import csv, re
from decimal import Decimal
from pathlib import Path
from datetime import datetime
from .constants import RAW_COLUMNS
from .errors import DataValidationError

TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+05:30$")
NUM = re.compile(r"^-?(?:0|[1-9]\d*)(?:\.\d{1,2})?$")

def _timestamp(s, row, col):
    if not TS.fullmatch(s or ""):
        raise ValueError(f"row {row}, {col}: expected ISO 8601 timestamp with explicit +05:30 and second precision")
    try: return datetime.fromisoformat(s)
    except ValueError: raise ValueError(f"row {row}, {col}: invalid timestamp {s!r}")

def _decimal(s, row, col):
    if not NUM.fullmatch(s or ""):
        raise ValueError(f"row {row}, {col}: expected finite decimal with at most 2 fractional digits")
    return Decimal(s)

def read_and_validate_csv(csv_path):
    errors, rows = [], []
    try:
        with Path(csv_path).open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, strict=True)
            try: header = next(reader)
            except StopIteration: raise DataValidationError(["file is empty"])
            if len(header) != len(set(header)): errors.append("header: duplicate column names")
            missing = [x for x in RAW_COLUMNS if x not in header]
            extra = [x for x in header if x not in RAW_COLUMNS]
            if missing: errors.append("header: missing required column(s): " + ", ".join(missing))
            if extra: errors.append("header: unexpected column(s): " + ", ".join(extra))
            if errors: raise DataValidationError(errors)
            seen = set()
            for line, vals in enumerate(reader, 2):
                if len(vals) != len(header):
                    errors.append(f"row {line}: expected {len(header)} fields, found {len(vals)}"); continue
                raw = {k:v.strip() for k,v in zip(header, vals)}
                r = {"_row":line, "trade_id":raw["trade_id"]}
                if not r["trade_id"]: errors.append(f"row {line}, trade_id: required value is blank")
                elif r["trade_id"] in seen: errors.append(f"row {line}, trade_id: duplicate identifier {r['trade_id']!r} after trimming")
                seen.add(r["trade_id"])
                for c in ("entry_time","exit_time"):
                    try: r[c] = _timestamp(raw[c], line, c)
                    except ValueError as e: errors.append(str(e))
                for c in ("position_value_inr","gross_pnl_inr","fees_inr"):
                    try: r[c] = _decimal(raw[c], line, c)
                    except Exception as e: errors.append(f"row {line}, {c}: {e}")
                if "position_value_inr" in r and r["position_value_inr"] <= 0: errors.append(f"row {line}, position_value_inr: must be strictly positive")
                if "fees_inr" in r and r["fees_inr"] < 0: errors.append(f"row {line}, fees_inr: must be nonnegative")
                if "entry_time" in r and "exit_time" in r:
                    if r["exit_time"] <= r["entry_time"]: errors.append(f"row {line}, exit_time: must be strictly later than entry_time")
                    if r["exit_time"].date() != r["entry_time"].date(): errors.append(f"row {line}, exit_time: must be on the same IST calendar date as entry_time")
                rows.append(r)
    except DataValidationError: raise
    except (OSError, UnicodeError, csv.Error) as e: raise DataValidationError([f"could not read valid UTF-8 CSV: {e}"])
    if not rows: errors.append("file contains zero trade rows")
    if errors: raise DataValidationError(errors, len(errors))
    return rows
