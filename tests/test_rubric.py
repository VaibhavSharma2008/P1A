import json
import math
import random
import tempfile
import unittest
from pathlib import Path
from statistics import mean, quantiles, stdev
from unittest.mock import patch

from p1a.analysis import analyze, chronological_split, evidence, fit_tree, matches, screen
from p1a.demo import recovery
from p1a.features import load_and_engineer
from p1a.generate import generate
from p1a.rubric import bootstrap, qualify, support_failures


class RubricTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            injected, _ = generate(tmp)  # inspected development fixtures only
            cls.trades, _ = load_and_engineer(injected)

    def test_discovery_and_holdout_support_boundaries(self):
        for side, limits in [("discovery", (40, 40, 20, 8, 8)), ("held_out", (25, 40, 15, 6, 6))]:
            at_limit = dict(zip(("matched_count", "nonmatched_count", "total_sessions",
                                 "matched_sessions", "nonmatched_sessions"), limits))
            self.assertEqual(support_failures(at_limit, side), [])
            for field in at_limit:
                self.assertEqual(len(support_failures(dict(at_limit, **{field: at_limit[field]-1}), side)), 1)

    def test_qualification_edges(self):
        d = {"return_difference_percentage_points": 1.}
        h = dict(matched_count=25, nonmatched_count=40, total_sessions=15, matched_sessions=6,
                 nonmatched_sessions=6, return_difference_percentage_points=.2, uncertainty={"interval_pp": [.01, .3]})
        for override, expected in [
            ({}, "held_out_supported"), (dict(matched_count=10), "tentative"),
            (dict(matched_count=9), "not_supported"), (dict(nonmatched_count=9), "not_supported"),
            (dict(return_difference_percentage_points=.199), "tentative"),
            (dict(return_difference_percentage_points=-1), "not_supported"),
            (dict(return_difference_percentage_points=0), "not_supported"),
            (dict(return_difference_percentage_points=None), "not_supported"),
            (dict(uncertainty={"interval_pp": [0, .3]}), "tentative"),
            (dict(uncertainty={}), "tentative")]:
            status, reasons, _ = qualify(d, h | override, 1)
            self.assertEqual(status, expected)
            self.assertEqual(bool(reasons), bool(override))

    def test_bootstrap_matches_whole_date_reference(self):
        rows = [dict(session_date=date, match=m, net_return_pct=y) for date, m, y in
                [(0, True, 2), (0, True, 4), (0, False, -1), (1, True, 7), (1, False, 2),
                 (2, True, 0), (2, False, 3), (2, False, -2)]]
        result = bootstrap(rows, lambda r: r["match"], 123)
        rng = random.Random(123)
        samples = []
        for _ in range(1000):
            sample = [r for day in [rng.randrange(3) for _ in range(3)] for r in rows if r["session_date"] == day]
            samples.append(mean(r["net_return_pct"] for r in sample if r["match"]) -
                           mean(r["net_return_pct"] for r in sample if not r["match"]))
        cutoffs = quantiles(samples, n=1000, method="inclusive")
        self.assertEqual(result["valid_resamples"], 1000)
        for actual, expected in zip(result["interval_pp"], [cutoffs[24], cutoffs[974]]):
            self.assertAlmostEqual(actual, expected)
        sparse = bootstrap(rows, lambda r: r["session_date"] == 0, 1)
        self.assertLess(sparse["valid_resamples"], 950)
        self.assertEqual(sparse["status"], "not_estimable")

    def test_frozen_order_and_no_holdout_refit(self):
        first = analyze(self.trades)
        d, h, _ = chronological_split(self.trades)
        with patch("p1a.analysis.fit_tree", wraps=fit_tree) as fit:
            second = analyze(d + [r | dict(net_return_pct=0, net_pnl_inr=0) for r in h])
        fit.assert_called_once_with(d)
        for key in ["rule_id", "conditions", "discovery", "screening_score"]:
            self.assertEqual([r[key] for r in first["findings"]], [r[key] for r in second["findings"]])
        self.assertEqual(second["result_status"], "no_sufficiently_supported_pattern")
        self.assertEqual(len(first["findings"]), 3)
        self.assertEqual(first, analyze(self.trades))
        flat = analyze([r | dict(net_return_pct=1) for r in self.trades])
        self.assertEqual(flat["findings"], [])

    def test_tree_leaf_constraints_and_rendered_arithmetic(self):
        d, h, _ = chronological_split(self.trades)
        todo = [fit_tree(d)]
        while todo:
            node = todo.pop()
            self.assertLessEqual(node.depth, 3)
            self.assertGreaterEqual(len(node.rows), max(30, math.ceil(.05*len(d))))
            if node.feature:
                todo.extend([node.left, node.right])
        result = json.loads(json.dumps(analyze(self.trades)))
        scores = []
        for finding in result["findings"]:
            rule = [(p["feature"], p["operator"], p["threshold"]) for p in finding["conditions"]]
            for side, rows in [("discovery", d), ("held_out", h)]:
                e = finding[side]
                for label, flag in [("matched", True), ("nonmatched", False)]:
                    g = [r for r in rows if matches(rule, r) == flag]
                    self.assertEqual(e[label+"_count"], len(g))
                    self.assertEqual(e[label+"_sessions"], len({r["session_date"] for r in g}))
                    self.assertAlmostEqual(e[label+"_mean_return_pct"], mean(r["net_return_pct"] for r in g))
                    self.assertAlmostEqual(e[label+"_mean_net_pnl_inr"], mean(r["net_pnl_inr"] for r in g))
                self.assertAlmostEqual(e["net_pnl_difference_inr"], e["matched_mean_net_pnl_inr"]-e["nonmatched_mean_net_pnl_inr"])
                self.assertAlmostEqual(e["return_difference_percentage_points"], e["matched_mean_return_pct"]-e["nonmatched_mean_return_pct"])
            e = finding["discovery"]
            score = abs(e["return_difference_percentage_points"])*math.sqrt(e["matched_count"]*e["nonmatched_count"]/len(d))/stdev(r["net_return_pct"] for r in d)
            self.assertAlmostEqual(finding["screening_score"], score)
            scores.append(score)
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_offline_recovery_exact_f1_boundary_and_direction(self):
        rows = [dict(trade_id=str(i), session_date="A", x=i) for i in range(7)]
        effect = {"return_difference_percentage_points": -1}
        finding = dict(rule_id="L", conditions=[dict(feature="x", operator="<=", threshold=4)],
                       discovery=effect, held_out=effect, evidence_status="held_out_supported")
        report = dict(split_metadata={"held_out_dates": ["A"]}, findings=[finding])
        truth = {key: list("23456") for key in ("late_frequency", "streak_holding")}
        scores = recovery(report, rows, truth)
        self.assertEqual(scores["late_frequency"]["comparisons"][0]["f1"], .60)
        self.assertTrue(scores["late_frequency"]["recovered"])
        self.assertFalse(scores["streak_holding"]["recovered"])
        finding["evidence_status"] = "tentative"
        self.assertFalse(recovery(report, rows, truth)["late_frequency"]["recovered"])
