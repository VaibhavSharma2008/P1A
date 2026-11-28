import copy
import json
import os
import unittest
from unittest.mock import patch

from p1a.gemini import MODEL, configured_provider
from p1a.report import generate_report, layout, packet
from tests.test_phase2 import fixture


class GeminiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = fixture("injected")
        evidence = packet(cls.result)
        cls.good = dict(run_id=evidence["run_id"], sections=layout(evidence),
                        disclosures_included=evidence["disclosures"])

    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "GEMINI_API_KEY": "mock", "P1A_GEMINI_LIVE_AUTHORIZED": "1",
            "P1A_GEMINI_FREE_TIER_VERIFIED": "1"}, clear=True))
        self.client = self.enterContext(patch("google.genai.Client"))
        self.call = self.client.return_value.__enter__.return_value.models.generate_content

    def test_closed_configuration(self):
        for name, value in [("GEMINI_API_KEY", ""), ("P1A_GEMINI_MODEL", "other"),
                            ("P1A_GEMINI_LIVE_AUTHORIZED", ""), ("P1A_GEMINI_FREE_TIER_VERIFIED", "")]:
            with patch.dict(os.environ, {name: value}):
                self.assertEqual(generate_report(self.result)[2], "unavailable")
        self.assertEqual(configured_provider("unverified-upload"), (None, None))
        self.client.assert_not_called()

    def test_valid_transport(self):
        self.call.return_value.text = json.dumps(self.good)
        _, report, status = generate_report(self.result)
        self.assertEqual((status, report["model_id"]), ("verified live", MODEL))
        args = self.call.call_args.kwargs
        self.assertEqual(set(json.loads(args["contents"])),
                         {"version", "run_id", "sections", "disclosures_included", "facts"})
        self.assertEqual(args["config"].response_mime_type, "application/json")
        self.assertIsNone(args["config"].tools)
        self.assertEqual(self.client.call_args.kwargs["http_options"].retry_options.attempts, 1)
        self.call.assert_called_once()

    def test_untrusted_and_unavailable(self):
        for key, value in [("run_id", "wrong"), ("disclosures_included", []),
                           ("narrative", "Buy now"), ("referenced_fact_ids", ["fake"])]:
            bad = copy.deepcopy(self.good)
            target = bad if key in bad else bad["sections"][0]
            target[key] = value
            self.call.return_value.text = json.dumps(bad)
            self.assertEqual(generate_report(self.result)[2], "failed validation")
        for text in [None, "{"]:
            self.call.return_value.text = text
            self.assertEqual(generate_report(self.result)[2], "failed validation")
        for error in [TimeoutError(), RuntimeError("429"), RuntimeError("model unavailable")]:
            self.call.side_effect = error
            self.assertEqual(generate_report(self.result)[1]["generator"], "deterministic_fallback")
