"""Regression checks against the frozen Studio chart payload and analysis contract."""
import hashlib
import json
import unittest
from pathlib import Path

from p1a.interface import adapt, prepare
from p1a.ui.studio_data import history

ARCHIVE = Path(__file__).resolve().parents[1] / "evaluation_v04"
# Compact snapshots of the v3 data.js charts, rounded to eight decimal places.
SNAPSHOTS = {
    "injected": "e9e465cf8b626f063c1bffe5c3a2412f90a714d5b03bfd0c48941f50f585b909",
    "null": "83d7617d5e1b3d95bbee77333a93cadcda3dca829f696edb3af3315f7d465a50",
}


def fixture(name):
    base, rows = prepare((ARCHIVE / f"{name}_patterns.csv").read_bytes())
    raw = json.loads((ARCHIVE / f"{name}_evidence.json").read_text(encoding="utf-8"))
    return base, rows, raw


def rounded(value):
    if isinstance(value, float):
        return round(value, 8)
    if isinstance(value, list):
        return [rounded(item) for item in value]
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    return value


class StudioHistoryTests(unittest.TestCase):
    def test_archived_charts_and_evidence(self):
        for name, digest in SNAPSHOTS.items():
            with self.subTest(name=name):
                base, rows, raw = fixture(name)
                result = adapt(base, raw)
                data = history(result, rows, name)
                self.assertEqual(data["run_id"], result["run_id"])
                self.assertEqual(data["limits"], result["limitations"])
                self.assertEqual(data["recovery"], {"recovered": 0, "total": 2} if name == "injected" else None)
                self.assertEqual([r["record"] for r in data["rules"]], result["candidates"])
                chart = {key: data[key] for key in ("dates", "pnl", "cut", "counts", "heat")}
                chart["rules"] = [{k: v for k, v in rule.items() if k != "record"} for rule in data["rules"]]
                encoded = json.dumps(rounded(chart), sort_keys=True, separators=(",", ":"), allow_nan=False)
                self.assertEqual(hashlib.sha256(encoded.encode()).hexdigest(), digest)

    def test_archived_recovery_requires_fixture_source_and_exact_hash(self):
        base, rows, raw = fixture("injected")
        result = adapt(base, raw)
        self.assertIsNone(history(result, rows, "upload")["recovery"])
        result["dataset_id"] = "0" * 64
        self.assertIsNone(history(result, rows, "injected")["recovery"])

    def test_non_estimable_interval(self):
        base, rows, raw = fixture("null")
        finding = raw["findings"][0]
        uncertainty = finding["held_out"]["uncertainty"]
        uncertainty.update(status="not_estimable", reason="fewer_than_950_valid_resamples", valid_resamples=940)
        del uncertainty["interval_pp"]
        finding["failed_gates"].remove("interval_includes_zero")
        finding["failed_gates"].append("interval_not_estimable")
        rule = history(adapt(base, raw), rows, "upload")["rules"][0]
        self.assertEqual(rule["ci"], [None, None])
        self.assertIn("interval_not_estimable", rule["gates"])

    def test_no_candidates_and_empty_heat_cell(self):
        base, rows, raw = fixture("null")
        raw["findings"] = []
        result = adapt(base, raw)
        discovery_end = result["split_summary"]["discovery"]["end_date"]
        for row in rows:
            if row["session_date"] <= discovery_end:
                row["prior_entries_60m"] = 0
        data = history(result, rows, "upload")
        self.assertEqual(data["rules"], [])
        self.assertEqual(data["heat"][0][1], [0, None])

    def test_invalid_contract_and_mismatched_rows(self):
        base, rows, raw = fixture("null")
        result = adapt(base, raw)
        with self.assertRaises(ValueError):
            history(result, rows[1:], "upload")
        result["aggregate"]["audited_count"] += 1
        with self.assertRaises(ValueError):
            history(result, rows, "upload")
