"""Graph data regressions for the two frozen histories."""
from pathlib import Path
import unittest
from unittest.mock import patch

from p1a.interface import execute, prepare
from p1a.ui import berry


class GraphDataTests(unittest.TestCase):
    def test_charts_use_current_fixture_and_rule(self):
        root = Path(__file__).resolve().parents[1] / "evaluation_v04"
        for fixture in ("injected", "null"):
            base, rows = prepare((root / f"{fixture}_patterns.csv").read_bytes())
            result = execute(base, rows)
            points = berry.session_totals(rows)
            self.assertEqual(len(points), len({r["session_date"] for r in rows}))
            self.assertAlmostEqual(points[-1]["realized"], sum(r["net_pnl_inr"] for r in rows), places=6)
            cutoff = result["split_summary"]["discovery"]["end_date"]
            discovery = [r for r in rows if r["session_date"] <= cutoff]
            held = [r for r in rows if r["session_date"] > cutoff]
            with patch.object(berry, "draw") as draw, patch.object(berry, "card"):
                berry.heatmap(discovery)
                cells = draw.call_args.args[0].to_dict()["data"]["values"]
                self.assertEqual(sum(int(c["count"].split()[-1]) for c in cells), len(discovery))
                for candidate in result["candidates"]:
                    berry.distribution(discovery, held, candidate)
                    groups = draw.call_args.args[0].to_dict()["data"]["values"]
                    counts = [candidate[side][group]["trades"]
                              for side in ("discovery", "held_out") for group in ("matching", "complement")]
                    self.assertEqual([int(g["group"].split("(")[1][:-1]) for g in groups], counts)
