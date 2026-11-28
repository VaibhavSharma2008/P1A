"""Presentation formatting and human-readable label mapping for p1a.analysis-ui.v1."""
from __future__ import annotations

import re

from p1a.report import number

QUALIFICATION_META = {
    "held_out_supported": (
        "Held-out supported",
        "supported",
        "Passed all discovery, held-out count/date, nonzero direction, >= 0.20*sigma magnitude, and 95% CI gates.",
    ),
    "tentative": (
        "Tentative (exploratory)",
        "tentative",
        "Aligned direction with >= 10 held-out trades per group, but failed >= 1 held-out support, magnitude, or CI gate.",
    ),
    "not_supported": (
        "Not supported",
        "not_supported",
        "Reversed or zero held-out difference, fewer than 10 trades in a held-out group, or no meaningful comparison.",
    ),
}

REASON_DESCRIPTIONS = {
    "nonzero_directions_do_not_match": "Discovery and held-out return differences do not share the same nonzero sign.",
    "held_out_magnitude": "Held-out |delta| is below the 0.20 * discovery sigma effect floor.",
    "interval_not_estimable": "Held-out nominal 95% CI could not be estimated (< 950 valid resamples or < 2 dates).",
    "interval_includes_zero": "Held-out nominal 95% CI includes zero.",
    "empty_comparison_group": "Matching or complement subgroup has zero trades in this partition.",
    "no_eligible_rules": "No multi-behaviour candidate rule satisfied discovery support gates.",
    "no_supported_candidates": "Audited candidates did not satisfy all held-out support, magnitude, direction, and CI gates.",
}

_BELOW_RE = re.compile(r"^(discovery|held_out)_(matched_count|nonmatched_count|total_sessions|matched_sessions|nonmatched_sessions)_below_(\d+)$")
_FIELD_LABELS = {
    "matched_count": "matching trades",
    "nonmatched_count": "complement trades",
    "total_sessions": "total IST dates",
    "matched_sessions": "matching IST dates",
    "nonmatched_sessions": "complement IST dates",
}


def format_pct(value: float | None, digits: int = 3) -> str:
    return "unavailable" if value is None else f"{number(value, digits)}%"


def format_pp(value: float | None, digits: int = 3) -> str:
    return "unavailable" if value is None else f"{number(value, digits)} pp"


def format_inr_per_trade(value: float | None, digits: int = 2) -> str:
    return "unavailable" if value is None else f"₹{number(value, digits)} per trade"


def qualification_meta(status: str) -> tuple[str, str, str]:
    return QUALIFICATION_META.get(
        status,
        (status.replace("_", " ").title(), "neutral", "Status provided by frozen evaluation contract."),
    )


def describe_reason_code(code: str) -> str:
    if code in REASON_DESCRIPTIONS:
        return f"{REASON_DESCRIPTIONS[code]} ({code})"
    match = _BELOW_RE.match(code)
    if match:
        partition, field, limit = match.groups()
        part_label = "Discovery" if partition == "discovery" else "Held-out"
        field_label = _FIELD_LABELS.get(field, field.replace("_", " "))
        return f"{part_label} {field_label} below minimum {limit} ({code})"
    return code.replace("_", " ")


def format_reason_summary(codes: list[str]) -> str:
    if not codes:
        return "None (all audited gates passed)"
    return "; ".join(describe_reason_code(code) for code in codes)


def format_condition_rows(conditions: list[dict]) -> list[dict]:
    rows = []
    for idx, cond in enumerate(conditions, start=1):
        availability = (
            "Post-close only (retrospective)"
            if cond["availability"] == "post_close"
            else "Known prior to entry (pre-entry)"
        )
        rows.append(
            {
                "#": idx,
                "Behaviour": cond["display_label"],
                "Rule predicate": f"{cond['display_label']} {cond['operator']} {cond['threshold']} {cond['unit']}",
                "Availability": availability,
            }
        )
    return rows


def format_partition_rows(partition: dict) -> list[dict]:
    rows = []
    for group_key, label in (("matching", "Matching subgroup"), ("complement", "Nonmatching complement")):
        group = partition[group_key]
        rows.append(
            {
                "Subgroup": label,
                "Trades (n)": group["trades"],
                "IST dates": group["session_dates"],
                "Mean return (%)": format_pct(group["mean_return_pct"]),
                "Mean net P&L (₹ / trade)": format_inr_per_trade(group["mean_net_pnl_inr"]),
            }
        )
    return rows


def format_ci_summary(ci: dict, delta_return_pp: float | None) -> str:
    if ci["status"] == "estimable":
        excludes = "excludes 0 pp" if ci["lower_pp"] > 0 or ci["upper_pp"] < 0 else "includes 0 pp"
        return (
            f"Point estimate {format_pp(delta_return_pp)} · "
            f"nominal 95% CI [{number(ci['lower_pp'])}, {number(ci['upper_pp'])}] pp ({excludes}) · "
            f"{ci['valid_resamples']}/{ci['resamples_requested']} valid resamples"
        )
    reason = describe_reason_code(ci["reason"]) if ci.get("reason") else "insufficient valid resamples"
    return (
        f"Held-out 95% CI not estimable · {reason} · "
        f"{ci['valid_resamples']}/{ci['resamples_requested']} valid resamples"
    )


def format_validation_errors(errors: list[dict]) -> list[dict]:
    rows = []
    for err in errors:
        rows.append(
            {
                "Row": str(err["row_number"]) if err.get("row_number") is not None else "File / header",
                "Field": err.get("field_name") or "—",
                "Code": err.get("code", "invalid_csv"),
                "Reason": err.get("message", "Invalid CSV content."),
            }
        )
    return rows


def format_gate_rows(candidate: dict, effect_floor_pp: float) -> list[dict]:
    ev = candidate["evidence"]
    ci = ev["held_out_return_ci"]
    held_delta = candidate["held_out"]["delta_return_pp"]
    ci_status = (
        "Unavailable (CI not estimable)"
        if ev["ci_excludes_zero"] is None
        else ("Pass (excludes 0 pp)" if ev["ci_excludes_zero"] else "Fail (includes 0 pp)")
    )
    return [
        {
            "Audit gate": "Discovery eligibility",
            "Outcome": "Pass",
            "Measured detail": f"Rank #{candidate['discovery_rank']} · screening score {candidate['discovery_score']:.3f} (not a p-value)",
        },
        {
            "Audit gate": "Held-out count & IST date minima",
            "Outcome": "Pass" if ev["support_gates_passed"] else "Fail",
            "Measured detail": (
                f"{candidate['held_out']['matching']['trades']} matching / {candidate['held_out']['complement']['trades']} complement trades · "
                f"{candidate['held_out']['matching']['session_dates']} / {candidate['held_out']['complement']['session_dates']} IST dates"
            ),
        },
        {
            "Audit gate": "Nonzero direction consistency",
            "Outcome": "Pass" if ev["direction_consistent"] else "Fail",
            "Measured detail": (
                f"Discovery {format_pp(candidate['discovery']['delta_return_pp'])} vs. "
                f"Held-out {format_pp(held_delta)}"
            ),
        },
        {
            "Audit gate": "Held-out effect magnitude floor",
            "Outcome": "Pass" if ev["magnitude_gate_passed"] else "Fail",
            "Measured detail": f"|{format_pp(held_delta)}| vs. floor {effect_floor_pp:.3f} pp (0.20 × discovery σ)",
        },
        {
            "Audit gate": "Nominal 95% bootstrap CI",
            "Outcome": ci_status,
            "Measured detail": format_ci_summary(ci, held_delta),
        },
    ]
