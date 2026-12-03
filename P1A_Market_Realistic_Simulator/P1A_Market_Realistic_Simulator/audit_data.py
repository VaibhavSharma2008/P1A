from pathlib import Path
from collections import Counter
from decimal import Decimal
import csv
from p1a_simulator import load_and_engineer

FILES = [Path("data/input/injected_patterns.csv"), Path("data/input/null_patterns.csv")]
REQUIRED = ["trade_id","entry_time","exit_time","position_value_inr","gross_pnl_inr","fees_inr"]

def audit(path):
    print(f"\n=== {path} ===")
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        headers = reader.fieldnames or []
    print(f"Rows: {len(rows):,}")
    print(f"Exact six-column schema: {headers == REQUIRED}")
    missing_cells = sum(1 for r in rows for c in REQUIRED if not (r.get(c) or "").strip())
    ids = [r["trade_id"].strip() for r in rows]
    duplicate_ids = sum(n-1 for n in Counter(ids).values() if n > 1)
    print(f"Missing required cells: {missing_cells}")
    print(f"Duplicate trade IDs: {duplicate_ids}")

    parsed=[]
    bad_ts=bad_money=bad_roundtrip=bad_values=0
    for r in rows:
        try:
            en=__import__("datetime").datetime.fromisoformat(r["entry_time"])
            ex=__import__("datetime").datetime.fromisoformat(r["exit_time"])
            if en.utcoffset().total_seconds()!=19800 or ex.utcoffset().total_seconds()!=19800: bad_ts+=1
            if ex<=en or ex.date()!=en.date(): bad_roundtrip+=1
            pv=Decimal(r["position_value_inr"]); gp=Decimal(r["gross_pnl_inr"]); fee=Decimal(r["fees_inr"])
            if not all(x.is_finite() for x in (pv,gp,fee)): bad_money+=1
            if pv<=0 or fee<0: bad_values+=1
            parsed.append((en,ex))
        except Exception:
            bad_ts+=1
    print(f"Timestamp parse/IST issues: {bad_ts}")
    print(f"Invalid round trips: {bad_roundtrip}")
    print(f"Invalid monetary values: {bad_money}")
    print(f"Nonpositive position / negative fees: {bad_values}")

    # Sweep-line count of overlapping position pairs, including simultaneous starts.
    events=[]
    for en,ex in parsed:
        events.append((en,1))
        events.append((ex,-1))
    events.sort(key=lambda x:(x[0],x[1]))  # exits before entries at same instant
    active=0; overlap_pairs=0; max_open=0
    for _,kind in events:
        if kind==-1:
            active-=1
        else:
            overlap_pairs+=active
            active+=1
            max_open=max(max_open,active)
    print(f"Overlapping trade pairs: {overlap_pairs:,}")
    print(f"Maximum simultaneous open positions: {max_open}")

    # Run the actual production validator and feature engine.
    table, report = load_and_engineer(path)
    formula_errors=0
    for raw, engineered in zip(sorted(rows,key=lambda x:(x["entry_time"],x["trade_id"])), table):
        expected=Decimal(raw["gross_pnl_inr"])-Decimal(raw["fees_inr"])
        if Decimal(engineered["net_pnl_inr"]) != expected:
            formula_errors+=1
    print(f"Production pipeline accepted: YES ({len(table):,} rows)")
    print(f"Net P&L formula mismatches: {formula_errors}")
    print(f"Quality warnings: {len(report.warnings)}")
    for warning in report.warnings[:5]:
        print(f"  WARNING: {warning}")
    if len(report.warnings)>5:
        print(f"  ... {len(report.warnings)-5} more warning(s)")
    return {
        "rows":len(rows),"missing":missing_cells,"duplicates":duplicate_ids,
        "timestamp_issues":bad_ts,"roundtrip_issues":bad_roundtrip,
        "money_issues":bad_money,"value_issues":bad_values,"formula_errors":formula_errors
    }

if __name__=="__main__":
    results=[]
    for file in FILES:
        if not file.exists():
            raise SystemExit(f"Missing file: {file}. Run the generator first.")
        results.append(audit(file))
    print("\n=== FINAL RESULT ===")
    failures=sum(any(v for k,v in r.items() if k!="rows") for r in results)
    print("PASS: no detected structural/accounting issues" if failures==0 else "REVIEW: issues detected above")
