from __future__ import annotations

import csv, json, random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .features import REQUIRED_COLUMNS, load_and_engineer

IST = timezone(timedelta(hours=5, minutes=30))


def _dates(count):
    day = datetime(2026, 7, 1, tzinfo=IST)
    result = []
    while len(result) < count:
        if day.weekday() < 5: result.append(day)
        day += timedelta(days=1)
    return result


def _make(path, seed, injected):
    rng, rows, trade_number = random.Random(seed), [], 0
    truth = {"late_frequency": [], "streak_holding": []}
    for day in _dates(70):
        entries = []
        for _ in range(rng.randint(14, 20)):
            minute = rng.randint(9 * 60 + 15, 15 * 60)
            # deterministic occasional ties, plus otherwise varied schedule
            if rng.random() < .08 and entries: minute = entries[-1][0]
            holding = rng.randint(8, 100)
            entries.append((minute, holding, rng.choice([5000, 7500, 10000, 15000, 20000, 30000, 50000])))
        entries.sort()
        prior_entries, completed, pending = [], 0, []
        for minute, holding, value in entries:
            while pending and pending[0][0] < minute:
                at = pending[0][0]; batch=[]
                while pending and pending[0][0] == at: batch.append(pending.pop(0)[1])
                completed = completed + len(batch) if all(x < 0 for x in batch) else 0
            frequency = sum(x >= minute - 60 and x < minute for x in prior_entries)
            late = minute >= 14 * 60
            ret = rng.gauss(0.03, 0.55)
            if injected:
                trade_id = f"T{trade_number + 1:05d}"
                if late and frequency >= 3:
                    ret += rng.gauss(-0.75, 0.16)
                    truth["late_frequency"].append(trade_id)
                if completed >= 2 and holding >= 55:
                    ret += rng.gauss(0.65, 0.16)
                    truth["streak_holding"].append(trade_id)
            fees = round(value * 0.00018 + rng.uniform(1, 4), 2)
            net = round(value * ret / 100, 2); gross = round(net + fees, 2)
            entry = day.replace(hour=0, minute=0, second=0) + timedelta(minutes=minute)
            exit_ = entry + timedelta(minutes=holding)
            trade_number += 1
            rows.append([f"T{trade_number:05d}", entry.isoformat(), exit_.isoformat(), f"{value:.2f}", f"{gross:.2f}", f"{fees:.2f}"])
            prior_entries.append(minute); pending.append((minute + holding, net)); pending.sort()
    with path.open("w", newline="", encoding="utf-8") as handle: csv.writer(handle).writerows([REQUIRED_COLUMNS, *rows])
    return truth


def generate(output_dir):
    output = Path(output_dir); output.mkdir(parents=True, exist_ok=True)
    injected, null = output / "injected_patterns.csv", output / "null_patterns.csv"
    _make(injected, 811, True); _make(null, 912, False)
    # This manifest is deliberately not loaded by analysis.py or CLI.
    (output / "synthetic_truth.json").write_text(json.dumps({"isolation": "offline only; discovery must never load this file", "seeds": {"injected": 811, "null": 912}, "generator_rules": "two noisy multifeature return associations; parameters withheld from model"}, indent=2), encoding="utf-8")
    return injected, null
