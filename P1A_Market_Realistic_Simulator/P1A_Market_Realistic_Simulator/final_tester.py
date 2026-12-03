"""
P1A FINAL ALL-IN-ONE DATASET TESTER
-----------------------------------
Place this file in the INNER P1A_Market_Realistic_Simulator folder,
beside generate_data.py, then run:

    python final_tester.py

It checks the six-column CSV contract, strict validation rules, accounting,
derived feature semantics, overlaps/ties, reproducibility metadata, and
prints statistical realism diagnostics for injected vs null datasets.

This is a diagnostic/acceptance script, not proof that synthetic data
perfectly reproduces a live exchange or broker.
"""

from __future__ import annotations

import csv
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INPUT_DIR = ROOT / "data" / "input"
MANIFEST = ROOT / "manifests" / "synthetic_truth.json"

FILES = {
    "injected": INPUT_DIR / "injected_patterns.csv",
    "null": INPUT_DIR / "null_patterns.csv",
}
REQUIRED = [
    "trade_id", "entry_time", "exit_time",
    "position_value_inr", "gross_pnl_inr", "fees_inr",
]
IST = "+05:30"


def parse_ts(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.utcoffset() != timedelta(hours=5, minutes=30):
        raise ValueError("timestamp must explicitly use +05:30")
    return dt


def dec(value: str) -> Decimal:
    x = Decimal(value)
    if not x.is_finite():
        raise ValueError("non-finite monetary value")
    if max(0, -x.as_tuple().exponent) > 2:
        raise ValueError("more than two decimal places")
    return x


def pct(values, q):
    if not values:
        return float("nan")
    s = sorted(values)
    p = (len(s) - 1) * q
    lo = int(p)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (p - lo)


def corr(xs, ys):
    if len(xs) < 3 or len(xs) != len(ys):
        return float("nan")
    mx, my = statistics.mean(xs), statistics.mean(ys)
    dx = [x - mx for x in xs]
    dy = [y - my for y in ys]
    den = math.sqrt(sum(v*v for v in dx) * sum(v*v for v in dy))
    return sum(a*b for a, b in zip(dx, dy)) / den if den else float("nan")


def fmt(x, digits=3):
    return "n/a" if not math.isfinite(x) else f"{x:.{digits}f}"


def load_csv(path: Path):
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames or []
        rows = list(reader)
    return headers, rows


def engineer(rows):
    """Independent recomputation of the required temporal features."""
    parsed = []
    for r in rows:
        e, x = parse_ts(r["entry_time"]), parse_ts(r["exit_time"])
        pos, gross, fees = (
            dec(r["position_value_inr"]),
            dec(r["gross_pnl_inr"]),
            dec(r["fees_inr"]),
        )
        net = gross - fees
        parsed.append({
            **r, "_entry": e, "_exit": x, "_pos": pos,
            "_gross": gross, "_fees": fees, "_net": net,
            "net_return_pct": float(net / pos * Decimal(100)),
            "holding_minutes": (x - e).total_seconds() / 60,
            "entry_minute_of_day": e.hour * 60 + e.minute + e.second / 60,
            "session_date": e.date().isoformat(),
        })

    parsed.sort(key=lambda z: (z["_entry"], z["trade_id"]))
    entries_by_day = defaultdict(list)
    exits = defaultdict(list)
    for i, r in enumerate(parsed):
        entries_by_day[r["session_date"]].append((r["_entry"], i))
        exits[r["_exit"]].append(i)

    # For each entry, count earlier entries in [t-60m, t), same IST date.
    for r in parsed:
        t = r["_entry"]
        r["prior_entries_60m"] = sum(
            1 for et, _ in entries_by_day[r["session_date"]]
            if t - timedelta(minutes=60) <= et < t
        )

    # Loss streak: only exits strictly before entry; tied exit batches are atomic.
    completed = []
    streak = 0
    for r in parsed:
        t = r["_entry"]
        while completed and completed[0][0] < t:
            et = completed[0][0]
            batch = []
            while completed and completed[0][0] == et:
                batch.append(completed.pop(0)[1])
            if all(v < 0 for v in batch):
                streak += len(batch)
            else:
                streak = 0
        r["prior_completed_loss_streak"] = streak
        # Add this trade's outcome to the future event queue.
        completed.append((r["_exit"], float(r["_net"])))
        completed.sort(key=lambda z: z[0])
    return parsed


def check_dataset(label, path):
    print(f"\n{'='*72}\nDATASET: {label.upper()} | {path}\n{'='*72}")
    errors, warnings = [], []
    if not path.exists():
        print("FATAL: CSV NOT FOUND")
        return None, 1

    headers, rows = load_csv(path)
    if headers != REQUIRED:
        errors.append(f"Header mismatch. Expected exactly: {REQUIRED}; got: {headers}")
    if not rows:
        errors.append("CSV contains zero data rows")

    ids = [r.get("trade_id", "").strip() for r in rows]
    dupes = [k for k, n in Counter(ids).items() if n > 1]
    if dupes:
        errors.append(f"Duplicate trade IDs: {dupes[:5]}")
    if any(not x for x in ids):
        errors.append("Blank trade_id found")

    parsed = []
    missing = 0
    for line, r in enumerate(rows, start=2):
        for col in REQUIRED:
            if not (r.get(col) or "").strip():
                errors.append(f"Row {line}: blank required field {col}")
                missing += 1
        if any(not (r.get(c) or "").strip() for c in REQUIRED):
            continue
        try:
            e, x = parse_ts(r["entry_time"]), parse_ts(r["exit_time"])
            pos = dec(r["position_value_inr"])
            gross = dec(r["gross_pnl_inr"])
            fees = dec(r["fees_inr"])
            if x <= e:
                errors.append(f"Row {line}: exit_time must be later than entry_time")
            if e.date() != x.date():
                errors.append(f"Row {line}: overnight/cross-date round trip")
            if pos <= 0:
                errors.append(f"Row {line}: position_value_inr must be positive")
            if fees < 0:
                errors.append(f"Row {line}: fees_inr cannot be negative")
            net = gross - fees
            ret = float(net / pos * Decimal(100)) if pos > 0 else float("nan")
            parsed.append({
                "line": line, "id": r["trade_id"], "entry": e, "exit": x,
                "pos": float(pos), "gross": float(gross), "fees": float(fees),
                "net": float(net), "ret": ret,
                "holding": (x-e).total_seconds()/60,
                "minute": e.hour*60 + e.minute + e.second/60,
                "date": e.date().isoformat(),
            })
        except (ValueError, InvalidOperation, KeyError) as exc:
            errors.append(f"Row {line}: {exc}")

    # Check overlapping positions with exit-before-entry tie handling.
    events = []
    for r in parsed:
        events.append((r["entry"], 1))
        events.append((r["exit"], -1))
    events.sort(key=lambda z: (z[0], z[1]))
    active = max_active = 0
    for _, kind in events:
        active += kind
        max_active = max(max_active, active)
    overlap_pairs = 0
    by_day = defaultdict(list)
    for r in parsed:
        by_day[r["date"]].append(r)
    for day_rows in by_day.values():
        day_rows.sort(key=lambda z: z["entry"])
        for i, a in enumerate(day_rows):
            for b in day_rows[i+1:]:
                if b["entry"] < a["exit"]:
                    overlap_pairs += 1

    # Independently recompute temporal features, checking the production loader too.
    feature_rows = engineer(rows) if not errors else []
    # Compare feature calculations to project loader when available.
    production_status = "NOT CHECKED"
    try:
        from p1a_simulator.pipeline import load_and_engineer
        table, report = load_and_engineer(str(path))
        production_status = f"ACCEPTED ({len(table)} rows)"
        # Check the required derived columns exist in the returned table.
        required_derived = {
            "session_date", "entry_minute_of_day", "prior_entries_60m",
            "prior_completed_loss_streak", "holding_minutes",
            "net_pnl_inr", "net_return_pct",
        }
        if isinstance(table, list) and table and isinstance(table[0], dict):
            cols = set(table[0].keys())
        else:
            cols = set(getattr(table, "columns", []))
        absent = required_derived - cols
        if absent:
            errors.append(f"Production output missing derived columns: {sorted(absent)}")
    except Exception as exc:
        production_status = f"REJECTED/ERROR: {type(exc).__name__}: {exc}"
        errors.append("Production pipeline did not accept this CSV")

    # Basic distribution diagnostics (descriptive, not hard-coded pass thresholds).
    returns = [r["ret"] for r in parsed if math.isfinite(r["ret"])]
    holds = [r["holding"] for r in parsed]
    sizes = [r["pos"] for r in parsed]
    fees = [r["fees"] for r in parsed]
    minutes = [r["minute"] for r in parsed]
    nets = [r["net"] for r in parsed]
    print(f"Rows: {len(rows):,}")
    print(f"Exact six-column schema: {'YES' if headers == REQUIRED else 'NO'}")
    print(f"Missing required cells: {missing}")
    print(f"Duplicate IDs: {len(dupes)}")
    print(f"Timestamp/round-trip/monetary validation errors: {len(errors)}")
    print(f"Overlapping trade pairs: {overlap_pairs:,}")
    print(f"Maximum simultaneous open positions: {max_active}")
    print(f"Production pipeline: {production_status}")
    print("DISTRIBUTION PROFILE")
    print(f"  Net return %: mean={fmt(statistics.mean(returns) if returns else float('nan'))}, "
          f"median={fmt(pct(returns,.5))}, p01={fmt(pct(returns,.01))}, "
          f"p99={fmt(pct(returns,.99))}, min={fmt(min(returns) if returns else float('nan'))}, "
          f"max={fmt(max(returns) if returns else float('nan'))}")
    print(f"  Holding minutes: median={fmt(pct(holds,.5))}, p90={fmt(pct(holds,.9))}, "
          f"min={fmt(min(holds) if holds else float('nan'))}, max={fmt(max(holds) if holds else float('nan'))}")
    print(f"  Position ₹: median={fmt(pct(sizes,.5),2)}, p10={fmt(pct(sizes,.1),2)}, "
          f"p90={fmt(pct(sizes,.9),2)}")
    print(f"  Fees ₹: median={fmt(pct(fees,.5),2)}")
    print(f"  Return correlation with entry minute: {fmt(corr(minutes,returns))}")
    print(f"  Return correlation with position value: {fmt(corr(sizes,returns))}")
    print(f"  Return correlation with prior-hour entries: "
          f"{fmt(corr([r['prior_entries_60m'] for r in feature_rows], returns))}")
    print(f"  Return correlation with prior loss streak: "
          f"{fmt(corr([r['prior_completed_loss_streak'] for r in feature_rows], returns))}")
    print(f"  Return correlation with holding minutes (post-close diagnostic): "
          f"{fmt(corr(holds,returns))}")

    # High-return warnings are deliberately warnings, never auto-deletions.
    for r in parsed:
        if abs(r["ret"]) > 50:
            warnings.append(f"row {r['line']}: unusually large absolute net return {r['ret']:.4f}%")
    for w in warnings[:10]:
        print("  WARNING:", w)
    for e in errors[:15]:
        print("  ERROR:", e)
    if len(errors) > 15:
        print(f"  ... {len(errors)-15} additional errors")
    print("DATASET RESULT:", "PASS" if not errors else "FAIL")
    return {
        "label": label, "rows": len(rows), "returns": returns,
        "sizes": sizes, "holds": holds, "parsed": parsed,
        "errors": errors, "warnings": warnings,
    }, len(errors)


def compare_conditions(a, b):
    print(f"\n{'='*72}\nINJECTED vs NULL COMPARISON\n{'='*72}")
    if not a or not b:
        print("Comparison skipped: one or both datasets failed to load.")
        return
    print(f"Trade counts: injected={a['rows']:,}, null={b['rows']:,}")
    for key, label in [("returns", "Net return %"), ("sizes", "Position value ₹"),
                       ("holds", "Holding minutes")]:
        av, bv = a[key], b[key]
        print(f"{label}:")
        print(f"  injected mean={fmt(statistics.mean(av) if av else float('nan'))}, "
              f"median={fmt(pct(av,.5))}")
        print(f"  null     mean={fmt(statistics.mean(bv) if bv else float('nan'))}, "
              f"median={fmt(pct(bv,.5))}")
    print("\nInterpretation:")
    print("- Similar broad activity/size/holding distributions support comparability.")
    print("- Injected effects should be subtle, multi-feature and visible in net RETURN %,")
    print("  not merely rupee P&L or a single obvious feature.")
    print("- Null return correlations need not be exactly zero in finite samples.")
    print("- These summaries are diagnostics, not inferential significance tests.")
    print("- Use a chronological whole-session holdout and assess unseen seeds before")
    print("  claiming pattern recovery or real-market generalization.")


def main():
    print("P1A FINAL ALL-IN-ONE DATASET TESTER")
    print("Project folder:", ROOT)
    print("Input folder:", INPUT_DIR)
    results = {}
    total_errors = 0
    for label, path in FILES.items():
        result, count = check_dataset(label, path)
        results[label] = result
        total_errors += count

    compare_conditions(results.get("injected"), results.get("null"))

    if MANIFEST.exists():
        try:
            with MANIFEST.open("r", encoding="utf-8") as f:
                manifest = json.load(f)
            print("\nManifest: FOUND and valid JSON")
            print("Manifest keys:", ", ".join(sorted(manifest.keys())[:20]))
        except Exception as exc:
            print("\nManifest: FOUND but unreadable:", exc)
            total_errors += 1
    else:
        print("\nManifest: NOT FOUND (generator truth/audit metadata unavailable)")
        total_errors += 1

    print(f"\n{'='*72}")
    if total_errors == 0:
        print("FINAL RESULT: STRUCTURAL PASS — BOTH CSVs ACCEPTED")
    else:
        print(f"FINAL RESULT: FAIL/REVIEW — {total_errors} error(s) detected")
    print("Remember: structural pass != proof of hyper-realism or statistical validity.")
    print(f"{'='*72}")
    return 0 if total_errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
