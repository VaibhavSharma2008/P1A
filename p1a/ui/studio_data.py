"""Project validated analysis evidence and its engineered trades into Studio charts."""
import json
from collections import defaultdict
from itertools import accumulate
from pathlib import Path
from statistics import quantiles

from p1a.analysis import chronological_split, matches
from p1a.interface import require, validate

SCORECARD = Path(__file__).resolve().parents[2] / "evaluation_v04/offline/scorecard.json"
NAMES = {"injected": "Injected history", "null": "Null history", "upload": "Uploaded history"}


def _recovery(dataset_id, source):
    if source != "injected":
        return None
    try:
        score = json.loads(SCORECARD.read_text(encoding="utf-8"))
        if dataset_id == score["injected"]["sha256"]:
            flags = [item["recovered"] for item in score["injections"].values()]
            if flags and all(type(flag) is bool for flag in flags):
                return {"recovered": sum(flags), "total": len(flags)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def _box(values):
    if not values:
        return [0, None, None, None, None, None]
    quartiles = quantiles(values, method="inclusive") if len(values) > 1 else values * 3
    return [len(values), min(values), *quartiles, max(values)]


def _rule(record, discovery, held):
    conditions = [(c["feature"], c["operator"], c["threshold"]) for c in record["conditions"]]
    boxes = []
    for side, partition in (("discovery", discovery), ("held_out", held)):
        groups = {True: [], False: []}
        for row in partition:
            groups[matches(conditions, row)].append(row["net_return_pct"])
        for match, group in ((True, "matching"), (False, "complement")):
            require(len(groups[match]) == record[side][group]["trades"])
            boxes.append(_box(groups[match]))
    evidence = record["evidence"]
    ci = evidence["held_out_return_ci"]
    return dict(id=record["rule_id"], status=evidence["qualification"], value=record["held_out"]["delta_return_pp"],
                ci=[ci["lower_pp"], ci["upper_pp"]], gates=evidence["reason_codes"], boxes=boxes, record=record)


def history(result, rows, source):
    """Build the Studio payload for one completed run, retaining every original rule record."""
    validate(result)
    discovery, held, meta = chronological_split(rows)
    for side, partition in (("discovery", discovery), ("held_out", held)):
        summary = result["split_summary"][side]
        dates = meta[side + "_dates"]
        require((len(partition), len(dates), dates[0], dates[-1]) ==
                (summary["trades"], summary["session_dates"], summary["start_date"], summary["end_date"]))

    dates = meta["discovery_dates"] + meta["held_out_dates"]
    daily = defaultdict(list)
    for row in rows:
        daily[row["session_date"]].append(row["net_pnl_inr"])
    pnl = list(accumulate(sum(daily[day]) for day in dates))

    cells = [[[] for _ in range(4)] for _ in range(3)]
    for row in discovery:
        streak = min(2, row["prior_completed_loss_streak"])
        entries = min(3, row["prior_entries_60m"])
        cells[streak][entries].append(row["net_return_pct"])
    heat = [[[len(values), sum(values) / len(values) if values else None] for values in band] for band in cells]
    return dict(dates=dates, pnl=pnl, cut=len(meta["discovery_dates"]), counts=[len(discovery), len(held)],
                heat=heat, rules=[_rule(record, discovery, held) for record in result["candidates"]],
                name=NAMES[source], recovery=_recovery(result["dataset_id"], source),
                run_id=result["run_id"], limits=result["limitations"], warnings=result["data_summary"]["warnings"])
