import csv, json
from pathlib import Path
from datetime import datetime
from decimal import Decimal
from .validation import read_and_validate_csv
from .features import engineer_features
from .quality import build_quality_report
from .constants import ANALYSIS_COLUMNS

def _s(v):
    if isinstance(v, datetime): return v.isoformat(timespec="seconds")
    if isinstance(v, Decimal): return format(v,"f")
    return v

def load_and_engineer(csv_path):
    rows=read_and_validate_csv(csv_path)
    engineered=engineer_features(rows)
    report=build_quality_report(csv_path,engineered)
    table=[{k:_s(r[k]) for k in ANALYSIS_COLUMNS} for r in engineered]
    return table,report

def process_csv(csv_path, output_csv=None, report_json=None):
    table,report=load_and_engineer(csv_path)
    if output_csv:
        p=Path(output_csv); p.parent.mkdir(parents=True,exist_ok=True)
        with p.open("w",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=ANALYSIS_COLUMNS); w.writeheader(); w.writerows(table)
    if report_json:
        p=Path(report_json); p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(json.dumps(report.to_dict(),indent=2),encoding="utf-8")
    return table,report
