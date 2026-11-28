import copy
import csv
import io
import itertools
import unittest
from pathlib import Path

from p1a.features import REQUIRED_COLUMNS, ValidationError, load_and_engineer
from p1a.interface import execute, prepare
from p1a.report import packet


TRADE = dict(zip(REQUIRED_COLUMNS, ("A", "2026-10-05T10:00:00+05:30", "2026-10-05T10:20:00+05:30",
                                    "20000", "160", "20")))


def load(rows, columns=REQUIRED_COLUMNS):
    data = io.StringIO(newline="")
    writer = csv.writer(data)
    writer.writerow(columns)
    writer.writerows([r.get(k, "") for k in columns] for r in rows)
    data.seek(0)
    return load_and_engineer(data)


class ReleaseContractTests(unittest.TestCase):
    def test_all_column_orders_are_equivalent(self):
        expected = load([TRADE])
        for order in itertools.permutations(REQUIRED_COLUMNS):
            self.assertEqual(load([TRADE], order), expected)

    def test_permutations_do_not_relax_rejection(self):
        order = tuple(reversed(REQUIRED_COLUMNS))
        for headers in (order[:-1], order + ("extra",), order + (order[0],),
                        order[:-1] + (order[0],)):
            with self.assertRaises(ValidationError):
                load([TRADE], headers)
        with self.assertRaises(ValidationError):
            load([TRADE, dict(TRADE, trade_id="B", fees_inr="-1")], order)

    def test_extremes_warn_without_altering_trade(self):
        row = dict(TRADE, position_value_inr="1000000", gross_pnl_inr="110000", fees_inr="10000")
        trades, report = load([row])
        self.assertEqual(len(report["warnings"]), 3)
        self.assertEqual(trades[0]["net_return_pct"], 10)
        self.assertEqual(trades[0]["net_pnl_inr"], 100000)
        self.assertEqual(report["rejected_rows"], 0)
        self.assertEqual(load([TRADE])[1]["warnings"], [])
        _, small = load([dict(TRADE, position_value_inr="100", gross_pnl_inr="-9", fees_inr="1")])
        self.assertEqual(len(small["warnings"]), 2)  # absolute return and relative fees

    def test_dense_overlap_ignores_exit_entry_ties(self):
        nine = [dict(TRADE, trade_id=str(i)) for i in range(9)]
        later = dict(TRADE, trade_id="later", entry_time=TRADE["exit_time"], exit_time="2026-10-05T10:21:00+05:30")
        self.assertEqual(load(nine + [later])[1]["warnings"], [])
        trades, report = load(nine + [TRADE, later])
        self.assertEqual(len(trades), 11)
        self.assertTrue(any("10 concurrent" in w for w in report["warnings"]))

    def test_invalid_types_and_conflicting_evidence_fail_closed(self):
        path = Path(__file__).resolve().parents[1]/"evaluation_v04"/"injected_patterns.csv"
        base, rows = prepare(path.read_bytes())
        result = execute(base, rows)
        for change in (lambda r: r.update(run_id=42), lambda r: r.update(run_id=" "),
                       lambda r: r["data_summary"].update(warnings=["valid", 123]),
                       lambda r: r["candidates"][0]["held_out"]["matching"].update(trades=50.0),
                       lambda r: r["candidates"][0]["evidence"].update(support_gates_passed=False),
                       lambda r: r["candidates"][0]["evidence"].update(direction_consistent=False),
                       lambda r: r["candidates"][0]["evidence"].update(magnitude_gate_passed=False),
                       lambda r: r["candidates"][0]["evidence"].update(reason_codes=["held_out_magnitude"])):
            bad = copy.deepcopy(result)
            change(bad)
            with self.assertRaises(ValueError):
                packet(bad)
        base["data_summary"]["warnings"] = [False]
        rejected = execute(base, rows)
        self.assertEqual(rejected["error"]["code"], "interface_contract_error")
        self.assertIsNone(rejected["null_result"])
