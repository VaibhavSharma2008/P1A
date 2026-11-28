"""Accessible Vega-Lite chart specifications for P1A Streamlit dashboard."""
from __future__ import annotations

from .formatting import format_pct, format_pp


def build_partition_comparison_chart(candidate: dict) -> dict | None:
    """Build grouped bar chart comparing matching vs complement mean net return (%)."""
    values = []
    for side, label in (("discovery", "Discovery (selection)"), ("held_out", "Held-out (audit)")):
        part = candidate[side]
        for group_key, group_label in (("matching", "Matching"), ("complement", "Complement")):
            group = part[group_key]
            if group["mean_return_pct"] is None:
                continue
            values.append(
                {
                    "Partition": label,
                    "Group": group_label,
                    "MeanReturnPct": group["mean_return_pct"],
                    "FormattedReturn": format_pct(group["mean_return_pct"]),
                    "Trades": group["trades"],
                    "Sessions": group["session_dates"],
                }
            )
    if not values:
        return None
    return {
        "height": 260,
        "data": {"values": values},
        "layer": [
            {
                "mark": {"type": "rule", "color": "#94a3b8", "strokeDash": [4, 4]},
                "encoding": {"y": {"datum": 0}},
            },
            {
                "mark": {"type": "bar", "cornerRadiusTopLeft": 3, "cornerRadiusTopRight": 3},
                "encoding": {
                    "x": {
                        "field": "Partition",
                        "type": "nominal",
                        "sort": ["Discovery (selection)", "Held-out (audit)"],
                        "axis": {"title": None, "labelAngle": 0, "labelFontSize": 12},
                    },
                    "xOffset": {"field": "Group", "sort": ["Matching", "Complement"]},
                    "y": {
                        "field": "MeanReturnPct",
                        "type": "quantitative",
                        "title": "Mean net return (%)",
                        "axis": {"gridColor": "#e2e8f0", "titleFontSize": 12},
                    },
                    "color": {
                        "field": "Group",
                        "type": "nominal",
                        "sort": ["Matching", "Complement"],
                        "scale": {"domain": ["Matching", "Complement"], "range": ["#0f766e", "#64748b"]},
                        "legend": {"title": "Subgroup", "orient": "top"},
                    },
                    "tooltip": [
                        {"field": "Partition", "type": "nominal"},
                        {"field": "Group", "type": "nominal", "title": "Subgroup"},
                        {"field": "FormattedReturn", "type": "nominal", "title": "Mean return"},
                        {"field": "Trades", "type": "quantitative", "title": "Trades (n)"},
                        {"field": "Sessions", "type": "quantitative", "title": "IST dates"},
                    ],
                },
            },
        ],
    }


def build_heldout_ci_chart(candidate: dict) -> dict | None:
    """Build forest-style plot of held-out mean return difference (pp) and nominal 95% CI."""
    ci = candidate["evidence"]["held_out_return_ci"]
    delta = candidate["held_out"]["delta_return_pp"]
    if ci["status"] != "estimable" or delta is None:
        return None
    low = ci["lower_pp"]
    high = ci["upper_pp"]
    span = max(abs(low), abs(high), abs(delta), 0.1)
    pad = span * 0.18
    domain_min = min(0.0, low, delta) - pad
    domain_max = max(0.0, high, delta) + pad
    accent = "#0f766e" if candidate["evidence"]["ci_excludes_zero"] else "#b45309"
    datum = {
        "low": low,
        "high": high,
        "estimate": delta,
        "zero": 0.0,
        "label": "Held-out delta",
        "EstimateLabel": format_pp(delta),
        "IntervalLabel": f"[{low:+.3f}, {high:+.3f}] pp",
        "Resamples": f"{ci['valid_resamples']}/{ci['resamples_requested']}",
    }
    return {
        "height": 110,
        "data": {"values": [datum]},
        "layer": [
            {
                "mark": {"type": "rule", "color": "#475569", "strokeDash": [4, 4], "strokeWidth": 1.5},
                "encoding": {
                    "x": {
                        "field": "zero",
                        "type": "quantitative",
                        "scale": {"domain": [domain_min, domain_max]},
                    }
                },
            },
            {
                "mark": {"type": "rule", "color": accent, "strokeWidth": 4},
                "encoding": {
                    "y": {"field": "label", "type": "nominal", "axis": {"title": None, "labels": False, "ticks": False}},
                    "x": {
                        "field": "low",
                        "type": "quantitative",
                        "title": "Held-out difference (matching minus complement, pp)",
                        "scale": {"domain": [domain_min, domain_max]},
                    },
                    "x2": {"field": "high"},
                    "tooltip": [
                        {"field": "EstimateLabel", "type": "nominal", "title": "Point estimate"},
                        {"field": "IntervalLabel", "type": "nominal", "title": "Nominal 95% CI"},
                        {"field": "Resamples", "type": "nominal", "title": "Valid resamples"},
                    ],
                },
            },
            {
                "mark": {"type": "point", "color": accent, "filled": True, "size": 140},
                "encoding": {
                    "y": {"field": "label", "type": "nominal"},
                    "x": {"field": "estimate", "type": "quantitative"},
                    "tooltip": [
                        {"field": "EstimateLabel", "type": "nominal", "title": "Point estimate"},
                        {"field": "IntervalLabel", "type": "nominal", "title": "Nominal 95% CI"},
                        {"field": "Resamples", "type": "nominal", "title": "Valid resamples"},
                    ],
                },
            },
        ],
    }
