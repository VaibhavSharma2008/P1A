"""Reporting has no access to trades, fixture metadata or offline scoring."""
from copy import deepcopy

from .gemini import configured_provider
from .interface import NO_MESSAGE, validate

FALLBACK = "Rule-based report · offline fallback · not AI-generated"
LIVE = "AI-generated explanation · based on computed synthetic evidence"


def number(value, digits=3):
    return "unavailable" if value is None else f"{value:+,.{digits}f}"


def conjunction(conditions):
    return " AND ".join(f"{p['display_label']} {p['operator']} {p['threshold']} {p['unit']}" for p in conditions)


def packet(result):
    validate(result)
    facts = []
    def fact(path, raw, label, display, unit="", rule=None):
        facts.append(dict(fact_id=path, rule_id=rule, evidence_path=path, label=label,
                          raw_value=raw, display_value=display, unit=unit))

    split, aggregate = result["split_summary"], result["aggregate"]
    summary = dict(valid_trades=result["data_summary"]["valid_rows"], target=result["method"]["target"],
                   summary_status=result["summary_status"], audited=aggregate["audited_count"],
                   supported=aggregate["held_out_supported_count"],
                   **{s:{k:split[s][k] for k in ("trades","session_dates")} for s in ("discovery","held_out")})
    fact("data_summary.valid_rows", summary["valid_trades"], "Validated history", f"{summary['valid_trades']} trades")
    for side in ("discovery", "held_out"):
        s = summary[side]
        fact(f"split_summary.{side}", s, side.replace("_"," ").title(), f"{s['trades']} trades across {s['session_dates']} IST dates")
    fact("aggregate", aggregate, "Frozen audit", f"{summary['audited']} audited rules · {summary['supported']} supported")
    for c in result["candidates"]:
        rid = c["rule_id"]
        def add(key, raw, label, display, unit=""):
            fact(f"candidates.{rid}.{key}", raw, label, display, unit, rid)
        add("conditions", c["conditions"], f"Rank {c['discovery_rank']} · {rid}", conjunction(c["conditions"]))
        e = c["evidence"]
        qualifier = "tentative (exploratory)" if e["qualification"] == "tentative" else e["qualification"]
        add("evidence.qualification", e["qualification"], "Qualification", qualifier)
        add("evidence.reason_codes", e["reason_codes"], "Gate failures", ", ".join(e["reason_codes"]) or "None")
        for side in ("discovery", "held_out"):
            part = c[side]
            for group in ("matching", "complement"):
                g = part[group]
                display = (f"{g['trades']} trades on {g['session_dates']} dates · mean return {number(g['mean_return_pct'])}%"
                           f" · mean P&L ₹{number(g['mean_net_pnl_inr'],2)} per trade")
                add(f"{side}.{group}", g, f"{side.replace('_',' ').title()} · {group}", display)
            add(f"{side}.delta_return_pp", part["delta_return_pp"], "Mean return difference", number(part["delta_return_pp"])+" pp", "pp")
            add(f"{side}.delta_mean_net_pnl_inr", part["delta_mean_net_pnl_inr"], "Mean P&L difference",
                "₹"+number(part["delta_mean_net_pnl_inr"],2)+" per trade", "₹ per trade")
        ci = e["held_out_return_ci"]
        interval = (f"[{number(ci['lower_pp'])}, {number(ci['upper_pp'])}] pp" if ci["status"]=="estimable"
                    else f"not estimable ({ci['reason']})")
        add("evidence.held_out_return_ci", ci, "Nominal, unadjusted 95% held-out CI",
            f"{interval} · {ci['valid_resamples']}/{ci['resamples_requested']} valid resamples", "pp")
    return deepcopy(dict(evidence_schema_version="p1a.report-evidence.v1", run_id=result["run_id"],
                analysis_schema_version=result["schema_version"], analysis_summary=summary,
                method_facts=dict(**result["method"], selection="Discovery-ranked, frozen on whole chronological IST dates",
                                  comparison="Matching minus same-partition complement", valid_resamples_min=950),
                facts=facts, candidate_facts=result["candidates"], disclosures=result["limitations"],
                no_supported_pattern=result["null_result"]["active"]))


def layout(p):
    groups = [(None,"overview","History and audit")] + [(c["rule_id"],c["rule_id"],"Rule "+c["rule_id"]) for c in p["candidate_facts"]]
    sections = []
    for rule, key, heading in groups:
        narrative = (NO_MESSAGE if p["no_supported_pattern"] else "Supported patterns were identified under the frozen synthetic rubric.") if rule is None else "The frozen rule compares matching trades with its complement."
        sections.append(dict(section_id=key, heading=heading, narrative=narrative,
                             referenced_fact_ids=[f["fact_id"] for f in p["facts"] if f["rule_id"] == rule]))
    return sections


def obj(**fields):
    return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)


def generate_report(result, request=None, *, model_id=None):
    """Validate evidence before selecting the explicitly enabled transport."""
    p = packet(result)
    sections = layout(p)
    required = dict(run_id=p["run_id"], sections=sections, disclosures_included=p["disclosures"])
    base = dict(**required, generator="deterministic_fallback", model_id=None,
                verification_status="passed", failure_reason=None)
    if request is None and model_id is None:
        request, model_id = configured_provider(result["dataset_id"])
    if request is None or not model_id:
        return p, base, "unavailable"
    # Closed vocabulary prevents unsupported causal, quantitative or advisory free text.
    alternatives = ["Read the held-out comparison alongside the discovery evidence.",
                    "The held-out interval describes uncertainty in the mean return difference."]
    strings = lambda values: dict(type="string", enum=list(dict.fromkeys(values)))
    section_schema = obj(section_id=strings(s["section_id"] for s in sections),
                         heading=strings(s["heading"] for s in sections),
                         narrative=strings([s["narrative"] for s in sections]+alternatives),
                         referenced_fact_ids=dict(type="array",items=strings(f["fact_id"] for f in p["facts"])))
    schema = obj(run_id=strings([p["run_id"]]), sections=dict(type="array",items=section_schema),
                 disclosures_included=dict(type="array",items=strings(p["disclosures"])))
    try:
        out = request(p, schema)
        if (set(out) != set(required) or out["run_id"] != p["run_id"] or out["disclosures_included"] != p["disclosures"]
                or len(out["sections"]) != len(sections)):
            raise ValueError("Invalid report envelope")
        for actual, expected in zip(out["sections"], sections):
            allowed = [expected["narrative"]] + (alternatives if expected["section_id"] != "overview" else [])
            if (set(actual) != set(expected) or actual["heading"] != expected["heading"]
                    or actual["section_id"] != expected["section_id"] or actual["narrative"] not in allowed
                    or sorted(actual["referenced_fact_ids"]) != sorted(expected["referenced_fact_ids"])):
                raise ValueError("Unverified report section")
    except (ValueError, TypeError, KeyError, AttributeError):
        return p, dict(base, failure_reason="provider_output_rejected"), "failed validation"
    except Exception:
        return p, dict(base, failure_reason="provider_unavailable"), "unavailable"
    return p, dict(base, **{"sections":out["sections"], "generator":"llm", "model_id":model_id}), "verified live"
