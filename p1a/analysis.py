from __future__ import annotations

from dataclasses import dataclass
from math import ceil, sqrt
from statistics import fmean, stdev

from .rubric import bootstrap, qualify, support_failures, SETTINGS, DISCLOSURE

FEATURES = ("entry_minute_of_day", "prior_entries_60m", "position_value_inr", "prior_completed_loss_streak", "holding_minutes")


@dataclass
class Node:
    rows: list
    depth: int
    feature: str | None = None
    threshold: float | None = None
    left: object = None
    right: object = None


def chronological_split(trades):
    dates = sorted({trade["session_date"] for trade in trades})
    if len(dates) < 2:
        raise ValueError("at least two session dates are required for chronological holdout")
    cutoff = max(1, round(len(dates) * .7))
    cutoff = min(cutoff, len(dates) - 1)
    discovery_dates, holdout_dates = set(dates[:cutoff]), set(dates[cutoff:])
    return ([row for row in trades if row["session_date"] in discovery_dates],
            [row for row in trades if row["session_date"] in holdout_dates],
            {"discovery_dates": sorted(discovery_dates), "held_out_dates": sorted(holdout_dates), "split_method": "chronological_whole_IST_session_date"})


def _sse(rows):
    if not rows: return 0.0
    mean = sum(row["net_return_pct"] for row in rows) / len(rows)
    return sum((row["net_return_pct"] - mean) ** 2 for row in rows)


def _best_split(rows, min_leaf):
    best = None
    base = _sse(rows)
    for feature in FEATURES:
        values = sorted({row[feature] for row in rows})
        if len(values) < 2: continue
        # Restrict thresholds to a deterministic coarse grid, preserving a shallow constrained tree.
        candidates = [values[i] for i in range(1, len(values)) if i % max(1, len(values)//12) == 0]
        for threshold in candidates:
            left, right = [row for row in rows if row[feature] <= threshold], [row for row in rows if row[feature] > threshold]
            if min(len(left), len(right)) < min_leaf: continue
            gain = base - _sse(left) - _sse(right)
            candidate = (gain, feature, threshold, left, right)
            if best is None or candidate[:3] > best[:3]: best = candidate
    return best


def fit_tree(discovery):
    min_leaf = max(30, ceil(len(discovery) * 0.05))

    def grow(rows, depth):
        node = Node(rows, depth)
        choice = _best_split(rows, min_leaf) if depth < 3 else None
        if choice and choice[0] > 0:
            _, node.feature, node.threshold, left, right = choice
            node.left, node.right = grow(left, depth + 1), grow(right, depth + 1)
        return node
    return grow(discovery, 0)


def extract_rules(tree):
    rules = []
    def walk(node, conditions):
        if node.feature is None:
            if len({condition[0] for condition in conditions}) >= 2:
                rules.append(tuple(conditions))
            return
        walk(node.left, conditions + [(node.feature, "<=", node.threshold)])
        walk(node.right, conditions + [(node.feature, ">", node.threshold)])
    walk(tree, [])
    return rules


def matches(rule, row):
    return all(row[feature] <= threshold if operator == "<=" else row[feature] > threshold for feature, operator, threshold in rule)


def evidence(rows, rule):
    groups = {True: [], False: []}
    for row in rows:
        groups[matches(rule, row)].append(row)
    out = {"total_sessions": len({r["session_date"] for r in rows})}
    for match, label in [(True, "matched"), (False, "nonmatched")]:
        group = groups[match]
        out[label + "_count"] = len(group)
        out[label + "_sessions"] = len({r["session_date"] for r in group})
        for key, field in [("return_pct", "net_return_pct"), ("net_pnl_inr", "net_pnl_inr")]:
            out[f"{label}_mean_{key}"] = fmean(r[field] for r in group) if group else None
    for field, delta in [("return_pct", "return_difference_percentage_points"),
                         ("net_pnl_inr", "net_pnl_difference_inr")]:
        out[delta] = (out["matched_mean_" + field] - out["nonmatched_mean_" + field]
                      if all(groups.values()) else None)
    return out


def screen(discovery, sigma):
    eligible = []
    rejected = []
    for rule in extract_rules(fit_tree(discovery)):
        rule_id = "R" + "".join("L" if op == "<=" else "R" for _, op, _ in rule)
        d = evidence(discovery, rule)
        failures = support_failures(d, "discovery")
        if not sigma:
            failures.append("zero_discovery_sd")
        if failures:
            rejected.append({"rule_id": rule_id, "reasons": failures})
            continue
        n, c = d["matched_count"], d["nonmatched_count"]
        score = abs(d["return_difference_percentage_points"]) * sqrt(n * c / (n + c)) / sigma
        eligible.append((score, rule_id, rule, d))
    eligible.sort(key=lambda item: (-item[0], len(item[2]), item[1]))
    return eligible, rejected


def analyze(trades):
    discovery, held_out, split = chronological_split(trades)
    sigma = stdev(r["net_return_pct"] for r in discovery) if len(discovery) > 1 else 0.0
    eligible, rejected = screen(discovery, sigma)
    frozen = tuple(eligible[:3])
    findings = []
    for rank, (score, rule_id, rule, d) in enumerate(frozen, 1):
        h = evidence(held_out, rule)
        for partition, summary, seed in [(discovery, d, rank), (held_out, h, 1000 + rank)]:
            summary["uncertainty"] = bootstrap(partition, lambda row: matches(rule, row), seed)
        status, reasons, aligned = qualify(d, h, sigma)
        findings.append({
            "rule_id": rule_id, "discovery_rank": rank, "screening_score": score,
            "conditions": [dict(feature=f, operator=op, threshold=v) for f, op, v in rule],
            "discovery": d, "held_out": h, "direction_consistency": aligned,
            "evidence_status": status, "failed_gates": reasons,
        })
    supported = sum(f["evidence_status"] == "held_out_supported" for f in findings)
    split.update(discovery_trades=len(discovery), held_out_trades=len(held_out))
    return {
        "split_metadata": split, "disclosure": DISCLOSURE,
        "method": {"tree": "shallow regression tree", "features": list(FEATURES),
                   "target": "net_return_pct", "policy": SETTINGS,
                   "min_leaf": max(30, ceil(.05 * len(discovery))),
                   "discovery_sample_sd_pct": sigma, "held_out_effect_floor_pp": .20 * sigma},
        "eligible_count": len(eligible), "screen_rejections": rejected, "supported_count": supported,
        "findings": findings, "result_status": "patterns_reported" if supported else "no_sufficiently_supported_pattern",
    }
