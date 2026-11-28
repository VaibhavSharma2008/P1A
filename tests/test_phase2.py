import copy
import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest

from p1a.interface import NO_MESSAGE, STATUSES, execute, prepare, validate
from p1a.report import FALLBACK, generate_report, layout, packet

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "evaluation_v04"


def fixture(name):
    return execute(*prepare((FIX / f"{name}_patterns.csv").read_bytes()))


class IntegrationTests(unittest.TestCase):
    def test_actual_fixtures_against_phase1_artifacts(self):
        for name in ("injected", "null"):
            r = fixture(name)
            validate(r)
            old = json.loads((FIX / f"{name}_evidence.json").read_text())
            self.assertEqual(r["aggregate"]["held_out_supported_count"], old["supported_count"])
            self.assertEqual(len(r["candidates"]),len(old["findings"]))
            for c,f in zip(r["candidates"],old["findings"]):
                self.assertEqual((c["rule_id"],c["discovery_rank"],c["discovery_score"]),
                                 (f["rule_id"],f["discovery_rank"],f["screening_score"]))
                self.assertEqual(c["evidence"]["qualification"],f["evidence_status"])
                self.assertEqual(c["evidence"]["reason_codes"],f["failed_gates"])
                ci=c["evidence"]["held_out_return_ci"]
                self.assertEqual([ci["lower_pp"],ci["upper_pp"]],f["held_out"]["uncertainty"]["interval_pp"])
                for side in ("discovery","held_out"):
                    for key,orig in [("matching","matched"),("complement","nonmatched")]:
                        for dest,src in [("trades","count"),("session_dates","sessions"),("mean_return_pct","mean_return_pct"),
                                         ("mean_net_pnl_inr","mean_net_pnl_inr")]:
                            self.assertEqual(c[side][key][dest],f[side][orig+"_"+src])
                    self.assertEqual(c[side]["delta_return_pp"],f[side]["return_difference_percentage_points"])
                    self.assertEqual(c[side]["delta_mean_net_pnl_inr"],f[side]["net_pnl_difference_inr"])

    def test_rejections_and_technical_error(self):
        header,line,*_ = (FIX/"null_patterns.csv").read_bytes().splitlines()
        for data in [b"",header,header+b",extra\n"+line,header.replace(b",fees_inr",b"")+b"\n"+line,
                     header+b"\n"+line+b"\n"+line,header+b"\n"+line.rsplit(b",",1)[0]+b",-2",
                     header+b"\n"+line.replace(b"+05:30",b"+00:00"),header+b"\n"+line.replace(b"T",b"xx")]:
            r=execute(*prepare(data))
            self.assertEqual(r["analysis_status"],"invalid_input")
            self.assertTrue(r["validation_errors"])
            self.assertIsNone(r["null_result"])
        r=execute(*prepare(header+b"\n"+line))
        self.assertEqual(r["analysis_status"],"analysis_failed")
        with self.assertRaises(ValueError):
            packet(r)

    def test_report_citations_and_displayed_measurements(self):
        for name in ("injected","null"):
            r=fixture(name)
            with patch.dict("os.environ",{"P1A_ALLOW_PAID_REPORTS":"0"}):
                p, report, _=generate_report(r)
            facts={f["fact_id"]:f for f in p["facts"]}
            refs=[i for section in report["sections"] for i in section["referenced_fact_ids"]]
            self.assertCountEqual(refs,facts.keys())
            for c in r["candidates"]:
                prefix="candidates."+c["rule_id"]+"."
                for side in ("discovery","held_out"):
                    part=c[side]
                    for group in ("matching","complement"):
                        g=part[group]
                        value=facts[prefix+side+"."+group]
                        self.assertEqual(value["raw_value"],g)
                        self.assertEqual(value["display_value"],
                            f"{g['trades']} trades on {g['session_dates']} dates · mean return {g['mean_return_pct']:+,.3f}%"
                            f" · mean P&L ₹{g['mean_net_pnl_inr']:+,.2f} per trade")
                    self.assertEqual(facts[prefix+side+".delta_return_pp"]["display_value"],f"{part['delta_return_pp']:+,.3f} pp")
                    self.assertEqual(facts[prefix+side+".delta_mean_net_pnl_inr"]["display_value"],
                                     f"₹{part['delta_mean_net_pnl_inr']:+,.2f} per trade")
                ci=c["evidence"]["held_out_return_ci"]
                self.assertEqual(facts[prefix+"evidence.held_out_return_ci"]["display_value"],
                                 f"[{ci['lower_pp']:+,.3f}, {ci['upper_pp']:+,.3f}] pp · "
                                 f"{ci['valid_resamples']}/{ci['resamples_requested']} valid resamples")

    def test_bad_contract_fails_closed_and_unestimable_is_preserved(self):
        base, rows = prepare((FIX/"null_patterns.csv").read_bytes())
        with patch("p1a.interface.analyze",return_value={}):
            self.assertEqual(execute(base,rows)["error"]["code"],"interface_contract_error")
        good=execute(base,rows)
        for mutate in (lambda r:r["method"].pop("target"),lambda r:r["aggregate"].update(audited_count=0),
                       lambda r:r["candidates"][0]["held_out"].update(delta_return_pp=200),
                       lambda r:r["candidates"][0]["evidence"]["held_out_return_ci"].update(valid_resamples=949)):
            r=copy.deepcopy(good)
            mutate(r)
            with self.assertRaises((KeyError,ValueError)):
                packet(r)
        from p1a.analysis import analyze
        from p1a.interface import adapt
        raw=analyze(rows)
        held=raw["findings"][0]
        held["held_out"]["uncertainty"].update(status="not_estimable",reason="fewer_than_950_valid_resamples",valid_resamples=940)
        del held["held_out"]["uncertainty"]["interval_pp"]
        held["failed_gates"].remove("interval_includes_zero")
        held["failed_gates"].append("interval_not_estimable")
        p=packet(adapt(base,raw))
        ci=next(f for f in p["facts"] if f["label"].endswith("held-out CI"))
        self.assertIn("not estimable",ci["display_value"])
        self.assertIsNone(ci["raw_value"]["lower_pp"])

    def test_reports_and_provider_failure_paths(self):
        r=fixture("null")
        with patch.dict("os.environ",{"P1A_ALLOW_PAID_REPORTS":"0"}):
            request=Mock()
            output=generate_report(r,request)
            self.assertEqual(output,generate_report(r,request))
            request.assert_not_called()
        p, report, outcome=output
        self.assertEqual(outcome,"unavailable")
        self.assertEqual(report["sections"][0]["narrative"],NO_MESSAGE)
        self.assertNotIn(r["dataset_id"],json.dumps(p))
        self.assertNotIn("trade_id",json.dumps(p))
        self.assertEqual(report["disclosures_included"],r["limitations"])
        expected=dict(run_id=p["run_id"],sections=layout(p),disclosures_included=p["disclosures"])
        with patch.dict("os.environ",{"P1A_ALLOW_PAID_REPORTS":"1","OPENAI_API_KEY":"unit-test-placeholder"}):
            self.assertEqual(generate_report(r)[2], "unavailable")
            for bad in ("run","reference","claim","status","disclosure"):
                payload=copy.deepcopy(expected)
                if bad=="run": payload["run_id"]="stale"
                if bad=="reference": payload["sections"][0]["referenced_fact_ids"]=["unknown"]
                if bad=="claim": payload["sections"][0]["narrative"]="Buy after 3 losses."
                if bad=="status": payload["sections"][0]["narrative"]="Supported patterns were identified."
                if bad=="disclosure": payload["disclosures_included"]=[]
                self.assertEqual(generate_report(r,Mock(return_value=payload),model_id="test-double")[2],"failed validation")
            self.assertEqual(generate_report(r,Mock(side_effect=TimeoutError),model_id="test-double")[2],"unavailable")
            self.assertEqual(generate_report(r,Mock(return_value=expected),model_id="test-double")[1]["generator"],"llm")

    @patch.dict("os.environ",{"P1A_ALLOW_PAID_REPORTS":"0"})
    def test_streamlit_switch_upload_report_and_repeat_analysis(self):
        app=AppTest.from_file(str(ROOT/"dashboard.py"),default_timeout=60).run()
        self.assertTrue(app.button[0].disabled)
        for source,name in [("Injected synthetic fixture","injected"),("Return-null synthetic fixture","null")]:
            app.selectbox[0].select(source).run()
            self.assertIsNone(app.session_state["report"])
            self.assertIsNone(app.session_state["result"])
            app.button[0].click().run()
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state["result"]["aggregate"]["held_out_supported_count"],int(name=="injected"))
            app.button[1].click().run()
            self.assertTrue(any(FALLBACK in w.value for w in app.markdown))
        old=app.session_state["result"]["run_id"]
        app.button[0].click().run()
        self.assertNotEqual(old,app.session_state["result"]["run_id"])
        self.assertIsNone(app.session_state["report"])
        app.selectbox[0].select("Upload standardized synthetic CSV").run()
        app.file_uploader[0].set_value(("history.csv",(FIX/"null_patterns.csv").read_bytes(),"text/csv")).run()
        app.button[0].click().run()
        self.assertEqual(app.session_state["result"]["null_result"]["message"],NO_MESSAGE)
        app.file_uploader[0].set_value(("history.csv",b"bad,header","text/csv")).run()
        self.assertTrue(app.button[0].disabled)
        self.assertIsNone(app.session_state["result"])
        self.assertIn("rejected",app.error[0].value)
        self.assertFalse(app.exception)
