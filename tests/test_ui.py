"""UI-only unit and Streamlit AppTest regression tests."""
from __future__ import annotations

import copy
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from p1a.interface import NO_MESSAGE, execute, prepare
from p1a.report import FALLBACK
from p1a.ui.charts import build_heldout_ci_chart, build_partition_comparison_chart
from p1a.ui.formatting import (
    describe_reason_code,
    format_ci_summary,
    format_condition_rows,
    format_gate_rows,
    format_inr_per_trade,
    format_partition_rows,
    format_pct,
    format_pp,
    format_validation_errors,
    qualification_meta,
)

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "evaluation_v04"


def _run_fixture(name: str) -> dict:
    base, rows = prepare((FIX / f"{name}_patterns.csv").read_bytes())
    return execute(base, rows)


class UIFormattingAndChartTests(unittest.TestCase):
    def test_units_signs_and_unavailable_formatting(self):
        self.assertEqual(format_pct(0.7), "+0.700%")
        self.assertEqual(format_pct(-0.125), "-0.125%")
        self.assertEqual(format_pct(None), "unavailable")
        self.assertEqual(format_pp(0.25), "+0.250 pp")
        self.assertEqual(format_pp(None), "unavailable")
        self.assertEqual(format_inr_per_trade(140.0), "₹+140.00 per trade")
        self.assertEqual(format_inr_per_trade(-25.5), "₹-25.50 per trade")
        self.assertEqual(format_inr_per_trade(None), "unavailable")

    def test_qualification_and_reason_mapping(self):
        for status in ("held_out_supported", "tentative", "not_supported"):
            label, variant, desc = qualification_meta(status)
            self.assertTrue(label and variant and desc)
        self.assertIn("25", describe_reason_code("held_out_matched_count_below_25"))
        self.assertIn("zero", describe_reason_code("interval_includes_zero").lower())

    def test_post_close_availability_and_not_estimable_ci(self):
        r = _run_fixture("injected")
        cand = copy.deepcopy(r["candidates"][0])
        cond_rows = format_condition_rows(
            [
                {
                    "feature": "entry_minute_of_day",
                    "operator": ">",
                    "threshold": 840.0,
                    "unit": "minutes after midnight IST",
                    "display_label": "Entry time",
                    "availability": "pre_entry",
                },
                {
                    "feature": "holding_minutes",
                    "operator": ">",
                    "threshold": 55.0,
                    "unit": "minutes",
                    "display_label": "Holding duration after close",
                    "availability": "post_close",
                },
            ]
        )
        self.assertIn("pre-entry", cond_rows[0]["Availability"].lower())
        self.assertIn("post-close", cond_rows[1]["Availability"].lower())

        self.assertIsNotNone(build_partition_comparison_chart(cand))
        self.assertIsNotNone(build_heldout_ci_chart(cand))

        cand["evidence"]["held_out_return_ci"].update(
            status="not_estimable",
            lower_pp=None,
            upper_pp=None,
            valid_resamples=910,
            reason="fewer_than_950_valid_resamples",
        )
        cand["evidence"]["ci_excludes_zero"] = None
        self.assertIsNone(build_heldout_ci_chart(cand))
        summary = format_ci_summary(cand["evidence"]["held_out_return_ci"], cand["held_out"]["delta_return_pp"])
        self.assertIn("not estimable", summary)
        self.assertIn("910/1000", summary)

        gates = format_gate_rows(cand, 0.20 * r["method"]["sigma_discovery_return_pct"])
        self.assertEqual(len(gates), 5)
        self.assertIn("not estimable", gates[-1]["Outcome"].lower())

    def test_partition_and_validation_error_tables(self):
        r = _run_fixture("null")
        part_rows = format_partition_rows(r["candidates"][0]["held_out"])
        self.assertEqual(len(part_rows), 2)
        self.assertIn("Matching", part_rows[0]["Subgroup"])
        self.assertIn("complement", part_rows[1]["Subgroup"].lower())

        err_rows = format_validation_errors(
            [{"code": "invalid_csv", "message": "Missing column", "row_number": None, "field_name": None}]
        )
        self.assertEqual(err_rows[0]["Row"], "File / header")
        self.assertEqual(err_rows[0]["Field"], "—")


class StreamlitDashboardTests(unittest.TestCase):
    @patch.dict("os.environ", {"P1A_ALLOW_PAID_REPORTS": "0"})
    def test_presets_upload_errors_and_contract_fail_closed(self):
        app = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=60).run()
        self.assertTrue(app.button[0].disabled)
        self.assertTrue(any("Select a synthetic example" in w.value for w in app.info))

        # 1. Injected preset: renders supported candidate without claiming O-09 pass
        app.selectbox[0].select("Injected synthetic fixture").run()
        self.assertFalse(app.button[0].disabled)
        app.button[0].click().run()
        self.assertFalse(app.exception)
        res_inj = app.session_state["result"]
        self.assertEqual(res_inj["summary_status"], "supported_patterns_found")
        self.assertEqual(res_inj["aggregate"]["held_out_supported_count"], 1)
        self.assertTrue(any("0 of 2" in w.value for w in app.markdown))
        app.button[1].click().run()
        self.assertTrue(any(FALLBACK in w.value for w in app.markdown))
        self.assertEqual(app.session_state["report"][1]["run_id"], res_inj["run_id"])

        # 2. Switch to null preset: stale result & report cleared, no_sufficiently_supported_pattern rendered
        app.selectbox[0].select("Return-null synthetic fixture").run()
        self.assertIsNone(app.session_state["result"])
        self.assertIsNone(app.session_state["report"])
        app.button[0].click().run()
        self.assertFalse(app.exception)
        res_null = app.session_state["result"]
        self.assertEqual(res_null["summary_status"], "no_sufficiently_supported_pattern")
        self.assertEqual(res_null["aggregate"]["held_out_supported_count"], 0)
        app.button[1].click().run()
        self.assertTrue(any(FALLBACK in w.value for w in app.markdown))

        # 3. Single-date CSV triggers analysis_failed (distinct from no_pattern)
        header, first_row, *_ = (FIX / "null_patterns.csv").read_bytes().splitlines()
        app.selectbox[0].select("Upload standardized synthetic CSV").run()
        app.file_uploader[0].set_value(("one_row.csv", header + b"\n" + first_row + b"\n", "text/csv")).run()
        self.assertFalse(app.button[0].disabled)
        app.button[0].click().run()
        self.assertEqual(app.session_state["result"]["analysis_status"], "analysis_failed")
        self.assertTrue(any("analysis_failed" in w.value for w in app.error))

        # 4. Empty CSV triggers full-file rejection and disables Analyze
        app.file_uploader[0].set_value(("empty.csv", b"", "text/csv")).run()
        self.assertTrue(app.button[0].disabled)
        self.assertIsNone(app.session_state["result"])
        self.assertTrue(any("rejected" in w.value for w in app.error))

    @patch.dict("os.environ", {"P1A_ALLOW_PAID_REPORTS": "0"})
    def test_interface_contract_error_and_zero_candidates_render_cleanly(self):
        app = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=60).run()
        app.selectbox[0].select("Return-null synthetic fixture").run()

        # Zero candidates state via real adapt/validate path
        base_res = _run_fixture("null")
        empty_cands = copy.deepcopy(base_res)
        empty_cands["candidates"] = []
        empty_cands["aggregate"] = dict(
            audited_count=0, held_out_supported_count=0, tentative_count=0, not_supported_count=0
        )
        empty_cands["null_result"] = dict(
            active=True,
            code="no_sufficiently_supported_pattern",
            reason_codes=["no_eligible_rules"],
            message=NO_MESSAGE,
        )
        with patch("p1a.interface.execute", return_value=empty_cands):
            app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("no_eligible_rules" in w.value for w in app.info))

        # Contract violation fails closed in dashboard's validate(r) guard and clears stale report
        app.button[1].click().run()
        self.assertIsNotNone(app.session_state["report"])
        bad_res = copy.deepcopy(base_res)
        bad_res["aggregate"]["audited_count"] = 99
        with patch("p1a.interface.execute", return_value=bad_res):
            app.button[0].click().run()
        self.assertIsNone(app.session_state["report"])
        self.assertTrue(any("Interface contract error" in w.value for w in app.error))
