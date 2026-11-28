"""Run from repository root: python -m drafts.build"""
from itertools import accumulate
from pathlib import Path
from statistics import quantiles
import json

from p1a.analysis import chronological_split, matches
from p1a.features import load_and_engineer

out = Path(__file__).resolve().parent
src = out.parent / "evaluation_v04"
rows, _ = load_and_engineer(src / "injected_patterns.csv")
evidence = json.loads((src / "injected_evidence.json").read_text())
discovery, held, meta = chronological_split(rows)
dates = meta["discovery_dates"] + meta["held_out_dates"]
assert (len(discovery), len(held), len(dates)) == (816, 356, 70)
pnl = list(accumulate(sum(r["net_pnl_inr"] for r in rows if r["session_date"] == date) for date in dates))
rules = evidence["findings"]
conditions = [tuple(c[k] for k in ("feature", "operator", "threshold")) for c in rules[0]["conditions"]]
boxes = []
for partition, key in [(discovery, "discovery"), (held, "held_out")]:
    for match in (True, False):
        values = sorted(r["net_return_pct"] for r in partition if matches(conditions, r) == match)
        assert len(values) == rules[0][key][("matched" if match else "nonmatched") + "_count"]
        boxes.append([len(values), values[0], *quantiles(values, method="inclusive"), values[-1]])

# Disjoint loss streak and entry frequency bins, discovery only.
cells = [[[] for _ in range(4)] for _ in range(3)]
for r in discovery:
    cells[min(2, r["prior_completed_loss_streak"])][min(3, r["prior_entries_60m"])].append(r["net_return_pct"])
heat = [[[len(v), sum(v)/len(v) if v else None] for v in row] for row in cells]
assert sum(n for row in heat for n, _ in row) == 816
assert round(pnl[-1], 2) == 4021.34
score = json.loads((src / "offline/scorecard.json").read_text())
assert not score["recovery_pass"] and all(not i["recovered"] for i in score["injections"].values())
payload = dict(dates=dates, pnl=pnl, boxes=boxes, heat=heat, rules=[
    [r["rule_id"], r["held_out"]["return_difference_percentage_points"],
     r["held_out"]["uncertainty"]["interval_pp"], r["evidence_status"], r["failed_gates"]] for r in rules])
template = (out / "template.html").read_text(encoding="utf-8-sig")
(out / "preview.html").write_text(template.replace("/*DATA*/null", json.dumps(payload)), encoding="utf-8")

