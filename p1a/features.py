from __future__ import annotations

import csv
import re
from contextlib import nullcontext
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

REQUIRED_COLUMNS = ("trade_id", "entry_time", "exit_time", "position_value_inr", "gross_pnl_inr", "fees_inr")
IST = timezone(timedelta(hours=5, minutes=30))


class ValidationError(ValueError):
    """Fatal CSV contract violations; no partial dataset is returned."""

    def __init__(self, message, quality=None, issues=None):
        super().__init__(message)
        self.quality = quality
        self.issues = issues or [dict(code="invalid_csv", message=message, row_number=None, field_name=None)]


def quality_summary(rows, invalid):
    dates = sorted({r["entry_time"].date().isoformat() for r in rows})
    outside = sum(r["entry_time"].weekday() >= 5 or r["entry_time"].strftime("%H:%M:%S") < "09:15:00"
                  or r["exit_time"].strftime("%H:%M:%S") > "15:30:00" for r in rows)
    warnings = [f"{outside} trades outside suggested weekday session hours."] if outside else []
    checks = [
        ("position value at least INR 1,000,000", lambda r: r["position_value_inr"] >= 1_000_000),
        ("absolute net return at least 10%", lambda r: abs(r["net_return_pct"]) >= 10),
        ("fees at least INR 1,000 or 1% of position value",
         lambda r: r["fees_inr"] >= 1000 or r["fees_inr"] * 100 >= r["position_value_inr"]),
    ]
    for label, predicate in checks:
        count = sum(predicate(r) for r in rows)
        if count:
            warnings.append(f"{count} trades with {label}.")
    # Positions occupy [entry, exit). Process closes before opens at the same instant.
    events = [(r[key], change) for r in rows for key, change in (("entry_time", 1), ("exit_time", -1))]
    active = peak = 0
    for _, change in sorted(events):
        active += change
        peak = max(peak, active)
    if peak >= 10:
        warnings.append(f"Dense overlap: peak of {peak} concurrent positions.")
    return dict(total_rows=len(rows)+invalid, valid_rows=len(rows), rejected_rows=invalid,
                distinct_session_dates=len(dates), start_date=dates[0] if dates else None,
                end_date=dates[-1] if dates else None, timestamp_convention="+05:30",
                warnings=warnings,
                feature_contract_version="O-01/O-03 approved")


def _timestamp(value: str, row_number: int, field: str) -> datetime:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+05:30", value):
        raise ValueError(f"row {row_number} {field}: expected YYYY-MM-DDTHH:MM:SS+05:30")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(f"row {row_number} {field}: must be ISO-8601 timestamp")
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(hours=5, minutes=30):
        raise ValueError(f"row {row_number} {field}: must carry +05:30 offset")
    return parsed.astimezone(IST)


def _money(value: str, row_number: int, field: str, positive: bool = False, nonnegative: bool = False) -> Decimal:
    try:
        amount = Decimal(value)
    except (InvalidOperation, ValueError):
        raise ValueError(f"row {row_number} {field}: invalid decimal")
    if not amount.is_finite() or amount.as_tuple().exponent < -2:
        raise ValueError(f"row {row_number} {field}: must be finite with at most 2 decimal places")
    if positive and amount <= 0:
        raise ValueError(f"row {row_number} {field}: must be strictly positive")
    if nonnegative and amount < 0:
        raise ValueError(f"row {row_number} {field}: must be nonnegative")
    return amount


def load_and_engineer(csv_path: str | Path):
    """Strictly load a six-column file and deterministically derive P1A fields."""
    errors, raw, seen = [], [], set()
    source = nullcontext(csv_path) if hasattr(csv_path, "read") else Path(csv_path).open("r", newline="", encoding="utf-8")
    with source as handle:
        reader = csv.DictReader(handle, strict=True)
        headers = reader.fieldnames or []
        if len(headers) != len(REQUIRED_COLUMNS) or set(headers) != set(REQUIRED_COLUMNS):
            raise ValidationError(f"CSV columns must be exactly: {', '.join(REQUIRED_COLUMNS)}")
        for row_number, row in enumerate(reader, start=2):
            try:
                if None in row or any(row[key] is None or not row[key].strip() for key in REQUIRED_COLUMNS):
                    missing = next((key for key in REQUIRED_COLUMNS if not (row[key] or "").strip()), None)
                    raise ValueError(f"row {row_number} {missing or 'columns'}: blank field or unexpected column")
                trade_id = row["trade_id"].strip()
                if trade_id in seen:
                    raise ValueError(f"row {row_number} trade_id: duplicate after trimming")
                seen.add(trade_id)
                entry, exit_ = _timestamp(row["entry_time"], row_number, "entry_time"), _timestamp(row["exit_time"], row_number, "exit_time")
                if exit_ <= entry:
                    raise ValueError(f"row {row_number} exit_time: must be after entry_time")
                if entry.date() != exit_.date():
                    raise ValueError(f"row {row_number} exit_time: overnight positions are not allowed")
                value = _money(row["position_value_inr"], row_number, "position_value_inr", positive=True)
                gross = _money(row["gross_pnl_inr"], row_number, "gross_pnl_inr")
                fees = _money(row["fees_inr"], row_number, "fees_inr", nonnegative=True)
                net = gross - fees
                raw.append(dict(trade_id=trade_id, entry_time=entry, exit_time=exit_, position_value_inr=value,
                                gross_pnl_inr=gross, fees_inr=fees, net_pnl_inr=net,
                                net_return_pct=Decimal(100) * net / value))
            except ValueError as error:
                errors.append(str(error))
    invalid = len(errors)
    if not raw and not errors:
        errors.append("CSV contains zero valid trades")
    if errors:
        sample = "; ".join(errors[:5])
        issues = []
        for msg in errors[:5]:
            location = re.match(r"row (\d+) (\w+):", msg)
            issues.append(dict(code="invalid_csv", message=msg, row_number=int(location[1]) if location else None,
                               field_name=location[2] if location else None))
        raise ValidationError(f"full-file rejection ({len(errors)} error(s)): {sample}", quality_summary(raw, invalid), issues)
    raw.sort(key=lambda item: (item["entry_time"], item["trade_id"]))
    _add_historical_features(raw)
    report = quality_summary(raw, 0)
    return [_serialize(item) for item in raw], report


def _add_historical_features(trades):
    entries_by_day: dict[object, deque] = defaultdict(deque)
    exits = sorted(trades, key=lambda item: item["exit_time"])
    exit_index, streak = 0, 0
    for trade in trades:
        entry = trade["entry_time"]
        # Completion batches are incorporated only when strictly before this entry.
        while exit_index < len(exits) and exits[exit_index]["exit_time"] < entry:
            batch_time = exits[exit_index]["exit_time"]
            batch = []
            while exit_index < len(exits) and exits[exit_index]["exit_time"] == batch_time:
                batch.append(exits[exit_index]); exit_index += 1
            streak = streak + len(batch) if all(item["net_pnl_inr"] < 0 for item in batch) else 0
        day_entries = entries_by_day[entry.date()]
        boundary = entry - timedelta(minutes=60)
        while day_entries and day_entries[0] < boundary:
            day_entries.popleft()
        trade["session_date"] = entry.date().isoformat()
        trade["entry_minute_of_day"] = entry.hour * 60 + entry.minute + entry.second / 60
        trade["prior_entries_60m"] = sum(previous < entry for previous in day_entries)
        trade["prior_completed_loss_streak"] = streak
        trade["holding_minutes"] = (trade["exit_time"] - entry).total_seconds() / 60
        day_entries.append(entry)


def _serialize(item):
    result = dict(item)
    for key in ("position_value_inr", "gross_pnl_inr", "fees_inr", "net_pnl_inr", "net_return_pct"):
        result[key] = float(result[key])
    result["entry_time"], result["exit_time"] = result["entry_time"].isoformat(), result["exit_time"].isoformat()
    return result
