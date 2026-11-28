"""Offline O-09 scorer. Run with python -m p1a.demo from the project root."""
import hashlib
import json
from pathlib import Path

from .analysis import analyze, matches
from .features import load_and_engineer
from .generate import _make
from .rubric import DISCLOSURE

# Fixed before generating or inspecting the v0.4 evaluation pair.
SEEDS = {"injected": 2026112801, "null": 2026112802}
DIRECTIONS = {"late_frequency": -1, "streak_holding": 1}


def save(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def recovery(report, trades, memberships):
    dates = set(report["split_metadata"]["held_out_dates"])
    held = {r["trade_id"]: r for r in trades if r["session_date"] in dates}
    injections = {}
    for name, direction in DIRECTIONS.items():
        truth = set(memberships[name]).intersection(held)
        comparisons = []
        for finding in report["findings"]:
            rule = [(p["feature"], p["operator"], p["threshold"]) for p in finding["conditions"]]
            predicted = {key for key, row in held.items() if matches(rule, row)}
            tp = len(truth & predicted)
            denominator = len(predicted) + len(truth)
            f1 = 2 * tp / denominator if denominator else 0.
            correct = all(finding[side]["return_difference_percentage_points"] is not None and
                          direction * finding[side]["return_difference_percentage_points"] > 0
                          for side in ("discovery", "held_out"))
            comparisons.append(dict(rule_id=finding["rule_id"], tp=tp, fp=len(predicted)-tp,
                                    fn=len(truth)-tp, f1=f1, correct_direction=correct,
                                    recovered=f1 >= .60 and correct and finding["evidence_status"] == "held_out_supported"))
        sessions = len({held[key]["session_date"] for key in truth})
        injections[name] = dict(direction=direction, held_out_trades=len(truth), held_out_dates=sessions,
                                adequate=len(truth) >= 25 and sessions >= 6,
                                recovered=any(c["recovered"] for c in comparisons), comparisons=comparisons)
    return injections


def run(directory):
    directory = Path(directory)
    private = directory / "offline"
    private.mkdir(parents=True, exist_ok=True)
    summary = dict(seeds=SEEDS, disclosure=DISCLOSURE, lineage="Fresh seeded histories from the original "
                   "70-session generator. Earlier seeds 811 and 912 had inspected holdouts.")
    for name, seed in SEEDS.items():
        path = directory / f"{name}_patterns.csv"
        memberships = _make(path, seed, name == "injected")
        trades, quality = load_and_engineer(path)
        report = analyze(trades)
        report["data_quality"] = quality
        save(directory / f"{name}_evidence.json", report)
        summary[name] = dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                             eligible=report["eligible_count"], audited=len(report["findings"]),
                             supported=report["supported_count"], result_status=report["result_status"])
        if name == "injected":
            save(private / "memberships.json", memberships)
            summary["injections"] = recovery(report, trades, memberships)
    injections = summary["injections"].values()
    summary["fixture_pass"] = len(injections) >= 2 and any(i["adequate"] for i in injections)
    summary["recovery_pass"] = any(i["recovered"] for i in injections)
    summary["null_pass"] = summary["null"]["supported"] == 0
    save(private / "scorecard.json", summary)
    return summary


if __name__ == "__main__":
    print(json.dumps(run("evaluation_replay"), indent=2))
