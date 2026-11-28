"""Local v1 adapter. Only this boundary translates the loader and ML output."""
import csv
import hashlib
import io
import json
import math
import uuid
from collections import Counter
from datetime import date

from .analysis import analyze
from .features import ValidationError, load_and_engineer
from .rubric import qualify, support_failures

SCHEMA = "p1a.analysis-ui.v1"
NO_PATTERN = "no_sufficiently_supported_pattern"
NO_MESSAGE = "No sufficiently supported pattern was identified under the frozen synthetic evaluation rubric."
LIMITS = ["Validation uses synthetic histories only.", "Observed associations cannot establish causation.",
          "No trading advice.", "Holding duration is observed after close.", "Returns are not risk-adjusted.",
          "Nominal 95% intervals are unadjusted for multiple comparisons. False discoveries are possible.",
          "Session clustering can leave cross-day dependence.", "A single holdout cannot establish real-world validity."]
FEATURES = {"entry_minute_of_day": ("Entry time", "minutes after midnight IST"),
            "prior_entries_60m": ("Prior entries in the past hour", "trades"),
            "position_value_inr": ("Position value", "₹"), "prior_completed_loss_streak": ("Prior completed losses", "trades"),
            "holding_minutes": ("Holding duration after close", "minutes")}
STATUSES = ("held_out_supported", "tentative", "not_supported")


def prepare(content):
    base = dict(schema_version=SCHEMA, run_id=str(uuid.uuid4()), dataset_id=hashlib.sha256(content).hexdigest(),
                analysis_status=None, summary_status=None, split_summary=None, method=None, candidates=[],
                aggregate=None, null_result=None, limitations=LIMITS.copy(), error=None, validation_errors=[],
                data_summary=dict(total_rows=None, valid_rows=None, invalid_rows=None, distinct_session_dates=None,
                                  start_date=None, end_date=None, timezone="+05:30", warnings=[]))
    try:
        rows, quality = load_and_engineer(io.StringIO(content.decode("utf-8-sig"), newline=""))
    except (ValidationError, UnicodeError, csv.Error) as exc:
        rows = []
        quality = getattr(exc, "quality", None)
        base.update(analysis_status="invalid_input", validation_errors=getattr(exc, "issues", [
            dict(code="invalid_csv", message=str(exc), row_number=None, field_name=None)]))
    if quality:
        base["data_summary"] = {k: quality[k] for k in ("total_rows", "valid_rows", "distinct_session_dates",
                                                         "warnings", "start_date", "end_date")}
        base["data_summary"].update(invalid_rows=quality["rejected_rows"], timezone=quality["timestamp_convention"])
    return base, rows


def partition(raw):
    out = dict(delta_return_pp=raw["return_difference_percentage_points"],
               delta_mean_net_pnl_inr=raw["net_pnl_difference_inr"])
    for key, prefix in [("matching", "matched"), ("complement", "nonmatched")]:
        out[key] = dict(trades=raw[prefix+"_count"], session_dates=raw[prefix+"_sessions"],
                        mean_return_pct=raw[prefix+"_mean_return_pct"], mean_net_pnl_inr=raw[prefix+"_mean_net_pnl_inr"])
    out["reason_codes"] = ["empty_comparison_group"] if out["delta_return_pp"] is None else []
    return out


def candidate(f):
    unc = f["held_out"]["uncertainty"]
    require(f["direction_consistency"] in ("consistent", "inconsistent", "not_estimable"))
    require(unc["status"] == "estimable" or (unc["status"] == "not_estimable" and "interval_pp" not in unc))
    low, high = unc["interval_pp"] if unc["status"] == "estimable" else (None, None)
    reasons = f["failed_gates"]
    ci = dict(status=unc["status"], lower_pp=low, upper_pp=high, level=.95, nominal=True,
              multiplicity_adjusted=False, method="whole_ist_date_cluster_percentile",
              resamples_requested=unc["repetitions"], valid_resamples=unc["valid_resamples"],
              reason=None if low is not None else unc["reason"])
    conditions = []
    for c in f["conditions"]:
        label, unit = FEATURES[c["feature"]]
        conditions.append(dict(**c, display_label=label, unit=unit,
                               availability="post_close" if c["feature"] == "holding_minutes" else "pre_entry"))
    return dict(rule_id=f["rule_id"], discovery_rank=f["discovery_rank"], discovery_score=f["screening_score"],
                conditions=conditions, discovery=partition(f["discovery"]), held_out=partition(f["held_out"]),
                evidence=dict(qualification=f["evidence_status"], reason_codes=reasons,
                              direction_consistent=f["direction_consistency"] == "consistent",
                              support_gates_passed=not any("_below_" in r for r in reasons),
                              magnitude_gate_passed="held_out_magnitude" not in reasons,
                              held_out_return_ci=ci, ci_excludes_zero=None if low is None else "interval_includes_zero" not in reasons))


def adapt(base, raw):
    split = raw["split_metadata"]
    require(split["split_method"] == "chronological_whole_IST_session_date")
    summary = dict(strategy="chronological_whole_ist_dates", rule_selection_frozen=True)
    for side in ["discovery", "held_out"]:
        dates = split[side+"_dates"]
        summary[side] = dict(start_date=dates[0], end_date=dates[-1], trades=split[side+"_trades"], session_dates=len(dates))
    m = raw["method"]
    require(m["tree"] == "shallow regression tree" and set(m["features"]) == set(FEATURES))
    policy = m["policy"]
    candidates = [candidate(f) for f in raw["findings"]]
    counts = Counter(c["evidence"]["qualification"] for c in candidates)
    none = {"patterns_reported": False, NO_PATTERN: True}[raw["result_status"]]
    result = dict(base, analysis_status="completed", summary_status=NO_PATTERN if none else "supported_patterns_found",
                  candidates=candidates, split_summary=summary,
                  aggregate=dict(audited_count=len(candidates), held_out_supported_count=raw["supported_count"],
                                 tentative_count=counts["tentative"], not_supported_count=counts["not_supported"]),
                  method=dict(family="shallow_regression_tree", target=m["target"], max_depth=policy["max_depth"],
                              min_leaf_size=m["min_leaf"], audit_cap=policy["max_audited"], ranking_basis=policy["score"],
                              sigma_discovery_return_pct=m["discovery_sample_sd_pct"], bootstrap_method="whole_ist_date_cluster_percentile",
                              bootstrap_resamples=policy["bootstrap_reps"], confidence_level=.95,
                              multiplicity_adjustment="none", policy_version=policy["version"]),
                  null_result=dict(active=none, code=NO_PATTERN if none else None,
                                   reason_codes=(["no_eligible_rules"] if not candidates else ["no_supported_candidates"]) if none else [],
                                   message=NO_MESSAGE if none else "Supported patterns identified on synthetic held-out dates."))
    validate(result)
    return result


def execute(base, rows):
    if base["analysis_status"] == "invalid_input":
        return base
    base = dict(base, run_id=str(uuid.uuid4()))
    try:
        raw = analyze(rows)
    except Exception:
        return dict(base, analysis_status="analysis_failed", error=dict(code="analysis_failed",
                    message="Analysis could not complete. Check that the history contains at least two IST dates."))
    try:
        return adapt(base, raw)
    except (KeyError, ValueError, IndexError, TypeError):
        return dict(base, analysis_status="analysis_failed", error=dict(code="interface_contract_error",
                    message="Analysis evidence did not satisfy the v1 contract."))


def require(condition):
    if not condition:
        raise ValueError("Invalid analysis evidence contract")


def text_value(value):
    return isinstance(value, str) and bool(value.strip())


def text_list(value):
    return isinstance(value, list) and all(text_value(v) for v in value)


def count_fields(obj, *keys):
    require(all(type(obj[k]) is int and obj[k] >= 0 for k in keys))


def numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


def check_qualification(c, split, sigma):
    """Cross-check the supplied decision with the same frozen ML policy. Never repair it."""
    def policy_input(side):
        part = c[side]
        return dict(return_difference_percentage_points=part["delta_return_pp"],
                    total_sessions=split[side]["session_dates"],
                    matched_count=part["matching"]["trades"], matched_sessions=part["matching"]["session_dates"],
                    nonmatched_count=part["complement"]["trades"], nonmatched_sessions=part["complement"]["session_dates"])
    discovery, held = policy_input("discovery"), policy_input("held_out")
    require(not support_failures(discovery, "discovery") and sigma > 0)
    e = c["evidence"]
    ci = e["held_out_return_ci"]
    held["uncertainty"] = {"interval_pp": [ci["lower_pp"], ci["upper_pp"]]} if ci["status"] == "estimable" else {}
    status, failures, direction = qualify(discovery, held, sigma)
    require(e["qualification"] == status and sorted(e["reason_codes"]) == sorted(failures))
    require(e["support_gates_passed"] is (not support_failures(held, "held_out")))
    require(e["magnitude_gate_passed"] is ("held_out_magnitude" not in failures))
    require(e["direction_consistent"] is (direction == "consistent"))


def validate(r):
    """Reject missing fields and inconsistent evidence before either consumer renders it."""
    json.dumps(r, allow_nan=False)
    require(r["schema_version"] == SCHEMA and r["analysis_status"] == "completed"
            and text_value(r["run_id"]) and text_value(r["dataset_id"]))
    require(r["error"] is None and r["validation_errors"] == [] and r["limitations"] == LIMITS)
    q, s, m = r["data_summary"], r["split_summary"], r["method"]
    require(set("total_rows valid_rows invalid_rows distinct_session_dates timezone warnings start_date end_date".split()) <= q.keys())
    require(q["timezone"] == "+05:30" and q["invalid_rows"] == 0 and q["valid_rows"] == q["total_rows"])
    require(text_list(q["warnings"]))
    count_fields(q, "total_rows", "invalid_rows", "valid_rows", "distinct_session_dates")
    require(set("family target max_depth min_leaf_size audit_cap ranking_basis sigma_discovery_return_pct bootstrap_method bootstrap_resamples confidence_level multiplicity_adjustment policy_version".split()) <= m.keys())
    require(m["family"] == "shallow_regression_tree" and m["target"] == "net_return_pct" and m["audit_cap"] == m["max_depth"] == 3
            and m["bootstrap_method"] == "whole_ist_date_cluster_percentile" and m["min_leaf_size"] >= 30
            and m["sigma_discovery_return_pct"] >= 0 and m["ranking_basis"] and m["policy_version"]
            and m["bootstrap_resamples"] == 1000 and m["confidence_level"] == .95 and m["multiplicity_adjustment"] == "none")
    require(s["rule_selection_frozen"] is True and s["strategy"] == "chronological_whole_ist_dates")
    d,h = s["discovery"],s["held_out"]
    count_fields(m, "min_leaf_size", "max_depth", "audit_cap", "bootstrap_resamples")
    require(numeric(m["sigma_discovery_return_pct"]) and text_value(m["ranking_basis"]) and text_value(m["policy_version"]))
    for side in (d, h):
        count_fields(side, "trades", "session_dates")
        for key in ("start_date", "end_date"):
            require(text_value(side[key]) and date.fromisoformat(side[key]).isoformat() == side[key])
    require(q["start_date"] == d["start_date"] and q["end_date"] == h["end_date"])
    require(d["start_date"] <= d["end_date"] < h["start_date"] <= h["end_date"])
    require(d["trades"]+h["trades"] == q["valid_rows"] and d["session_dates"]+h["session_dates"] == q["distinct_session_dates"])
    cs, a, n = r["candidates"], r["aggregate"], r["null_result"]
    require(isinstance(cs, list))
    count_fields(a, "audited_count", *(k+"_count" for k in STATUSES))
    require(len({c["rule_id"] for c in cs}) == len(cs) == a["audited_count"] <= 3)
    counts = Counter()
    for rank, c in enumerate(cs, 1):
        count_fields(c, "discovery_rank")
        require(text_value(c["rule_id"]) and c["discovery_rank"] == rank and numeric(c["discovery_score"]))
        require(len({p["feature"] for p in c["conditions"]}) >= 2)
        for p in c["conditions"]:
            require((p["display_label"],p["unit"]) == FEATURES[p["feature"]] and p["operator"] in ("<=", ">")
                    and numeric(p["threshold"]) and p["availability"] == ("post_close" if p["feature"]=="holding_minutes" else "pre_entry"))
        for side in ("discovery", "held_out"):
            part = c[side]
            require(text_list(part["reason_codes"]))
            left, right = part["matching"], part["complement"]
            require(left["trades"] + right["trades"] == s[side]["trades"])
            for group in (left, right):
                count_fields(group, "trades", "session_dates")
                require(0 <= group["session_dates"] <= min(group["trades"], s[side]["session_dates"]))
            for mean, diff in [("mean_return_pct","delta_return_pp"),("mean_net_pnl_inr","delta_mean_net_pnl_inr")]:
                for group in (left,right):
                    require(numeric(group[mean]) if group["trades"] else group[mean] is None)
                if left["trades"] and right["trades"]:
                    require(numeric(part[diff]) and math.isclose(left[mean]-right[mean], part[diff], abs_tol=1e-10))
                else:
                    require(part[diff] is None and part["reason_codes"])
        e = c["evidence"]
        require(e["qualification"] in STATUSES and text_list(e["reason_codes"]))
        require(all(isinstance(e[k],bool) for k in ("direction_consistent","support_gates_passed","magnitude_gate_passed")))
        counts[e["qualification"]] += 1
        ci = e["held_out_return_ci"]
        count_fields(ci, "resamples_requested", "valid_resamples")
        require(ci["method"] == m["bootstrap_method"] and ci["nominal"] is True and ci["multiplicity_adjusted"] is False
                and ci["level"] == .95 and ci["resamples_requested"] == 1000 and 0 <= ci["valid_resamples"] <= 1000)
        if ci["status"] == "estimable":
            require(ci["valid_resamples"] >= 950 and numeric(ci["lower_pp"]) and numeric(ci["upper_pp"])
                    and ci["lower_pp"] <= ci["upper_pp"] and ci["reason"] is None
                    and e["ci_excludes_zero"] is (ci["lower_pp"] > 0 or ci["upper_pp"] < 0))
        else:
            require(ci["status"] == "not_estimable" and text_value(ci["reason"]) and ci["lower_pp"] is ci["upper_pp"] is e["ci_excludes_zero"] is None)
        check_qualification(c, s, m["sigma_discovery_return_pct"])
    require(all(a[k+"_count"] == counts[k] for k in STATUSES))
    active = counts["held_out_supported"] == 0
    require(n["active"] is active and n["code"] == (NO_PATTERN if active else None) and text_list(n["reason_codes"])
            and n["message"] == (NO_MESSAGE if active else "Supported patterns identified on synthetic held-out dates.")
            and r["summary_status"] == (NO_PATTERN if active else "supported_patterns_found"))
