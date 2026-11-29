"""UI-only unit and Streamlit AppTest regression tests."""
from __future__ import annotations

import copy
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from p1a.interface import NO_MESSAGE, execute, prepare
from tests.studio_driver import dispatch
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
    def test_presets_upload_errors_and_contract_fail_closed(self):
        app = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=60).run()
        self.assertIsNone(app.session_state["studio"]["history"])
        state = dispatch(app, "analyze", source="injected")
        self.assertEqual(state["result"]["aggregate"]["held_out_supported_count"], 1)
        self.assertEqual(state["history"]["recovery"], {"recovered": 0, "total": 2})
        state = dispatch(app, "report", run_id=state["result"]["run_id"])
        self.assertEqual(state["report"]["run_id"], state["result"]["run_id"])
        state = dispatch(app, "change")
        self.assertIsNone(state["report"])
        self.assertIsNone(state["history"])
        state = dispatch(app, "analyze", source="null")
        self.assertTrue(state["result"]["null_result"]["active"])
        content = (FIX / "null_patterns.csv").read_text().splitlines()
        state = dispatch(app, "analyze", source="upload", csv="\n".join(content[:2]))
        self.assertIn("analysis_failed", state["error"])
        state = dispatch(app, "analyze", source="upload", csv="")
        self.assertIn("rejected", state["error"])
        self.assertIsNone(state["result"])

    def test_interface_contract_error_and_zero_candidates_render_cleanly(self):
        app = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=60).run()
        result = _run_fixture("null")
        result.update(candidates=[], aggregate=dict(audited_count=0, held_out_supported_count=0,
                      tentative_count=0, not_supported_count=0), null_result=dict(active=True,
                      code="no_sufficiently_supported_pattern", reason_codes=["no_eligible_rules"], message=NO_MESSAGE))
        with patch("p1a.interface.execute", return_value=result):
            state = dispatch(app, "analyze", source="null")
        self.assertEqual(state["history"]["rules"], [])
        state = dispatch(app, "report", run_id=result["run_id"])
        self.assertTrue(state["report"])
        result["aggregate"]["audited_count"] = 99
        with patch("p1a.interface.execute", return_value=result):
            state = dispatch(app, "analyze", source="null")
        self.assertIn("Interface contract error", state["error"])
        self.assertIsNone(state["report"])
