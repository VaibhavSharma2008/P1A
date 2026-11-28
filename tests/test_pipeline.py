import csv
import tempfile
import unittest
from pathlib import Path

from p1a.features import ValidationError, load_and_engineer
from p1a.analysis import analyze
from p1a.generate import generate


HEADERS = ["trade_id", "entry_time", "exit_time", "position_value_inr", "gross_pnl_inr", "fees_inr"]


def row(trade_id, entry, exit_, value=20000, gross=160, fees=20):
    return [trade_id, entry, exit_, str(value), str(gross), str(fees)]


def engineered(rows):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "trades.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            csv.writer(handle).writerows([HEADERS, *rows])
        return load_and_engineer(path)


class FeatureContractTests(unittest.TestCase):
    def test_accounting_example(self):
        trades, _ = engineered([row("A", "2026-10-05T10:05:00+05:30", "2026-10-05T10:35:00+05:30")])
        self.assertEqual(trades[0]["net_pnl_inr"], 140.0)
        self.assertEqual(trades[0]["net_return_pct"], 0.7)

    def test_unsorted_input_is_order_invariant(self):
        rows = [
            row("B", "2026-10-05T10:10:00+05:30", "2026-10-05T10:40:00+05:30", gross=-20, fees=0),
            row("A", "2026-10-05T09:10:00+05:30", "2026-10-05T09:50:00+05:30", gross=-10, fees=0),
        ]
        first, _ = engineered(rows)
        second, _ = engineered(list(reversed(rows)))
        self.assertEqual(first, second)

    def test_frequency_boundaries_and_simultaneous_entries(self):
        trades, _ = engineered([
            row("LEFT", "2026-10-05T09:00:00+05:30", "2026-10-05T09:05:00+05:30"),
            row("OLD", "2026-10-05T08:59:00+05:30", "2026-10-05T09:04:00+05:30"),
            row("SAME1", "2026-10-05T10:00:00+05:30", "2026-10-05T10:05:00+05:30"),
            row("SAME2", "2026-10-05T10:00:00+05:30", "2026-10-05T10:05:00+05:30"),
        ])
        by_id = {trade["trade_id"]: trade for trade in trades}
        self.assertEqual(by_id["SAME1"]["prior_entries_60m"], 1)
        self.assertEqual(by_id["SAME2"]["prior_entries_60m"], 1)

    def test_streak_is_strict_cross_day_and_batch_safe(self):
        trades, _ = engineered([
            row("L1", "2026-10-05T09:15:00+05:30", "2026-10-05T09:30:00+05:30", gross=-10, fees=0),
            row("L2", "2026-10-05T09:16:00+05:30", "2026-10-05T09:30:00+05:30", gross=-10, fees=0),
            row("W", "2026-10-05T09:17:00+05:30", "2026-10-05T09:30:00+05:30", gross=0, fees=0),
            row("AT_EXIT", "2026-10-05T09:30:00+05:30", "2026-10-05T09:40:00+05:30"),
            row("AFTER", "2026-10-05T09:31:00+05:30", "2026-10-05T09:40:00+05:30"),
            row("NEXTDAY", "2026-10-06T09:15:00+05:30", "2026-10-06T09:20:00+05:30"),
        ])
        by_id = {trade["trade_id"]: trade for trade in trades}
        self.assertEqual(by_id["AT_EXIT"]["prior_completed_loss_streak"], 0)
        self.assertEqual(by_id["AFTER"]["prior_completed_loss_streak"], 0)
        self.assertEqual(by_id["NEXTDAY"]["prior_completed_loss_streak"], 0)

    def test_all_loss_batch_continues_across_days(self):
        trades, _ = engineered([
            row("L1", "2026-10-05T09:15:00+05:30", "2026-10-05T09:30:00+05:30", gross=-10, fees=0),
            row("L2", "2026-10-05T09:16:00+05:30", "2026-10-05T09:30:00+05:30", gross=-10, fees=0),
            row("NEXT", "2026-10-06T09:15:00+05:30", "2026-10-06T09:20:00+05:30"),
        ])
        self.assertEqual({x["trade_id"]: x for x in trades}["NEXT"]["prior_completed_loss_streak"], 2)

    def test_invalid_input_rejects_entire_file(self):
        with self.assertRaises(ValidationError) as caught:
            engineered([row("A", "2026-10-05T10:00:00+05:30", "2026-10-05T10:00:00+05:30")])
        self.assertIn("exit_time", str(caught.exception))

    def test_future_open_trade_and_simultaneous_reset_are_unavailable(self):
        def at(hm):
            return f"2026-10-05T{hm}:00+05:30"
        for future in (-30, 30):
            rows = [row("old", at("09:00"), at("09:10"), gross=-5, fees=0),
                    row("open", at("09:15"), at("10:00"), gross=future, fees=0),
                    row("reset", at("09:20"), at("09:30"), gross=20, fees=20),
                    row("tie", at("09:30"), at("10:01")),
                    row("later", at("09:31"), at("10:02"))]
            trades, _ = engineered(rows)
            self.assertEqual([r["prior_completed_loss_streak"] for r in trades], [0, 1, 1, 1, 0])
            self.assertEqual(trades[3]["prior_entries_60m"], 3)

    def test_analysis_keeps_session_holdout_and_multifeature_rules(self):
        with tempfile.TemporaryDirectory() as directory:
            injected, _ = generate(directory)
            trades, _ = load_and_engineer(injected)
            result = analyze(trades)
        split = result["split_metadata"]
        self.assertFalse(set(split["discovery_dates"]) & set(split["held_out_dates"]))
        self.assertEqual(result["method"]["features"], ["entry_minute_of_day", "prior_entries_60m", "position_value_inr", "prior_completed_loss_streak", "holding_minutes"])
        for finding in result["findings"]:
            self.assertGreaterEqual(len({condition["feature"] for condition in finding["conditions"]}), 2)
            self.assertIn("held_out", finding)
            self.assertIn(finding["evidence_status"], {"held_out_supported", "tentative", "not_supported"})

    def test_generation_is_deterministic_and_truth_is_not_csv_column(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            first_injected, _ = generate(first)
            second_injected, _ = generate(second)
            self.assertEqual(first_injected.read_bytes(), second_injected.read_bytes())
            with first_injected.open(encoding="utf-8") as handle:
                self.assertEqual(next(csv.reader(handle)), HEADERS)
