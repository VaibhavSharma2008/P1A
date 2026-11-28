"""Launch with python -m streamlit run dashboard.py."""
from __future__ import annotations

import html
from hashlib import sha256
from pathlib import Path

import streamlit as st

from p1a import interface as p1a_interface
from p1a.interface import LIMITS
from p1a.report import FALLBACK, LIVE, conjunction, generate_report, number
from p1a.ui.charts import build_heldout_ci_chart, build_partition_comparison_chart
from p1a.ui.formatting import (
    format_ci_summary,
    format_condition_rows,
    format_gate_rows,
    format_inr_per_trade,
    format_partition_rows,
    format_pp,
    format_reason_summary,
    format_validation_errors,
    qualification_meta,
)
from p1a.ui.styles import inject_styles, render_badge, render_hero, render_status_banner

FIXTURES = Path(__file__).resolve().parent / "evaluation_v04"
SOURCES = {
    "Injected synthetic fixture": "injected_patterns.csv",
    "Return-null synthetic fixture": "null_patterns.csv",
}
REQUIRED_CSV_HINT = (
    "Required six-column CSV (`+05:30` IST timestamps, same-day exit > entry): "
    "`trade_id`, `entry_time`, `exit_time`, `position_value_inr`, `gross_pnl_inr`, `fees_inr`."
)


def _render_rule_detail(candidate: dict, effect_floor_pp: float) -> None:
    evidence = candidate["evidence"]
    qual_label, qual_variant, qual_desc = qualification_meta(evidence["qualification"])
    badge_html = render_badge(f"{qual_label} ({evidence['qualification']})", qual_variant)

    st.markdown(
        f"**Selected rule:** `Rank #{candidate['discovery_rank']}` · `{html.escape(candidate['rule_id'])}` &nbsp; {badge_html}",
        unsafe_allow_html=True,
    )
    st.caption(
        f"{qual_desc} Discovery screening score: `{candidate['discovery_score']:.3f}` (ranking heuristic only, not a p-value)."
    )

    with st.expander("Rule conditions & data-availability timing", expanded=True):
        st.table(format_condition_rows(candidate["conditions"]))

    col_disc, col_hold = st.columns(2)
    with col_disc:
        st.markdown(
            '<div class="p1a-panel-header p1a-panel-discovery">DISCOVERY · Rule selection &amp; ranking</div>',
            unsafe_allow_html=True,
        )
        disc = candidate["discovery"]
        st.table(format_partition_rows(disc))
        disc_reasons = format_reason_summary(disc["reason_codes"]) if disc["reason_codes"] else "Both subgroups populated"
        st.markdown(
            f'<div class="p1a-contrast-card"><strong>Matching minus complement:</strong> '
            f'{html.escape(format_pp(disc["delta_return_pp"]))} · '
            f'{html.escape(format_inr_per_trade(disc["delta_mean_net_pnl_inr"]))}<br>'
            f'<span style="color:#475569;font-size:0.84rem;">Contrast status: {html.escape(disc_reasons)}</span></div>',
            unsafe_allow_html=True,
        )

    with col_hold:
        st.markdown(
            '<div class="p1a-panel-header p1a-panel-heldout">HELD-OUT · Frozen rule audit (no refit)</div>',
            unsafe_allow_html=True,
        )
        held = candidate["held_out"]
        st.table(format_partition_rows(held))
        held_reasons = format_reason_summary(held["reason_codes"]) if held["reason_codes"] else "Both subgroups populated"
        st.markdown(
            f'<div class="p1a-contrast-card"><strong>Matching minus complement:</strong> '
            f'{html.escape(format_pp(held["delta_return_pp"]))} · '
            f'{html.escape(format_inr_per_trade(held["delta_mean_net_pnl_inr"]))}<br>'
            f'<span style="color:#475569;font-size:0.84rem;">Contrast status: {html.escape(held_reasons)}</span></div>',
            unsafe_allow_html=True,
        )

    st.markdown("**Subgroup vs. complement mean net return (%) across partitions**")
    bar_spec = build_partition_comparison_chart(candidate)
    if bar_spec is not None:
        st.vega_lite_chart(bar_spec, width="stretch")
    else:
        st.info("Mean return chart unavailable because subgroup returns are missing.")

    ci = evidence["held_out_return_ci"]
    st.subheader("Held-out mean return difference & nominal 95% CI")
    st.caption(
        "Two-sided nominal, unadjusted 95% percentile bootstrap interval · 1,000 whole-IST-date cluster resamples "
        "(requires >= 950 valid resamples). Dashed line at 0 pp marks equal subgroup and complement means; "
        "date clustering does not remove cross-day dependence."
    )
    ci_summary = format_ci_summary(ci, candidate["held_out"]["delta_return_pp"])
    ci_spec = build_heldout_ci_chart(candidate)
    if ci_spec is not None:
        st.markdown(f"**{ci_summary}**")
        st.vega_lite_chart(ci_spec, width="stretch")
    else:
        st.warning(ci_summary)

    st.markdown("**Frozen qualification gates & unmet criteria**")
    st.table(format_gate_rows(candidate, effect_floor_pp))
    if evidence["reason_codes"]:
        st.caption(f"Unmet gate details: {format_reason_summary(evidence['reason_codes'])}")


def findings(r: dict) -> None:
    st.header("3 · Analysis overview & frozen audit")
    agg = r["aggregate"]
    split = r["split_summary"]
    method = r["method"]
    null_info = r["null_result"]

    if null_info["active"]:
        detail = null_info["message"]
        if agg["tentative_count"]:
            detail += (
                f" {agg['tentative_count']} tentative exploratory rule(s) appear below, "
                "but tentative findings do not upgrade the aggregate no-pattern status."
            )
        render_status_banner(
            "No sufficiently supported pattern · no_sufficiently_supported_pattern",
            detail,
            variant="nopattern",
        )
    else:
        render_status_banner(
            "Held-out supported association(s) observed · supported_patterns_found",
            f"{null_info['message']} Exploratory synthetic evidence only; held-out support under O-05 "
            "does not prove causality or O-09 injection recovery.",
            variant="supported",
        )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric(
        "Validated trades",
        f"{r['data_summary']['valid_rows']:,}",
        f"{r['data_summary']['distinct_session_dates']} IST dates",
    )
    m2.metric(
        "Discovery partition",
        f"{split['discovery']['trades']:,} trades",
        f"{split['discovery']['session_dates']} IST dates",
    )
    m3.metric(
        "Held-out partition",
        f"{split['held_out']['trades']:,} trades",
        f"{split['held_out']['session_dates']} IST dates",
    )
    m4.metric(
        "Frozen audit (max 3)",
        f"{agg['audited_count']} audited",
        f"{agg['held_out_supported_count']} supported · {agg['tentative_count']} tentative · {agg['not_supported_count']} not supported",
    )

    st.table(
        [
            {
                "Partition": "Discovery (rule selection)" if side == "discovery" else "Held-out (frozen audit)",
                "Trades": s["trades"],
                "IST dates": s["session_dates"],
                "First IST date": s["start_date"],
                "Last IST date": s["end_date"],
                "Rule selection": "Fitted & ranked here" if side == "discovery" else "Frozen prior to audit",
            }
            for side in ("discovery", "held_out")
            for s in [split[side]]
        ]
    )

    effect_floor_pp = 0.20 * method["sigma_discovery_return_pct"]
    with st.expander("Method parameters & separate offline O-09 QA reference"):
        st.markdown(
            f"- **Model family & target:** `{method['family']}` targeting `{method['target']}` "
            f"(max depth `{method['max_depth']}`, min leaf `{method['min_leaf_size']}`, audit cap `{method['audit_cap']}`)\n"
            f"- **Discovery σ (`sigma_discovery_return_pct`):** `{method['sigma_discovery_return_pct']:.4f}%` · "
            f"**Held-out 0.20σ effect floor:** `{effect_floor_pp:.4f} pp`\n"
            f"- **Uncertainty & multiplicity:** `{method['bootstrap_resamples']}` whole-IST-date cluster resamples, "
            f"`{int(method['confidence_level'] * 100)}%` nominal CI, multiplicity adjustment `{method['multiplicity_adjustment']}`, "
            f"policy `{method['policy_version']}`\n"
            "- **Separate archived O-09 QA context (offline artifact, not part of this run):** "
            "On the frozen v0.4 evaluation pair, the injected fixture recorded **0 of 2** injected associations recovered "
            "under the full rubric. The supported rule had F1 0.541. A different rule reached F1 0.653 "
            "with 16 held-out matches, below the required 25. "
            "The predeclared return-null fixture passed with **0** `held_out_supported` rules."
        )

    st.header("4 · Candidates in frozen discovery-rank order")
    if not r["candidates"]:
        st.info("No eligible multi-behaviour rules satisfied the discovery gates (`no_eligible_rules`).")
        return

    st.caption(
        "Rules are ordered strictly by frozen discovery screening score (never re-ranked by held-out outcomes). "
        "Each candidate uses >= 2 distinct approved behaviours."
    )
    summary_rows = []
    for c in r["candidates"]:
        ev = c["evidence"]
        ci = ev["held_out_return_ci"]
        qual_label, _, _ = qualification_meta(ev["qualification"])
        ci_text = (
            f"[{number(ci['lower_pp'])}, {number(ci['upper_pp'])}] pp"
            if ci["status"] == "estimable"
            else f"Not estimable ({ci['reason']})"
        )
        summary_rows.append(
            {
                "Rank": c["discovery_rank"],
                "Rule ID": c["rule_id"],
                "Conjunction": conjunction(c["conditions"]),
                "Discovery matches": c["discovery"]["matching"]["trades"],
                "Discovery diff (pp)": format_pp(c["discovery"]["delta_return_pp"]),
                "Held-out matches": c["held_out"]["matching"]["trades"],
                "Held-out diff (pp)": format_pp(c["held_out"]["delta_return_pp"]),
                "Nominal 95% CI": ci_text,
                "Qualification": f"{qual_label} ({ev['qualification']})",
                "Unmet gates": format_reason_summary(ev["reason_codes"]),
            }
        )
    st.table(summary_rows)

    st.header("5 · Partition evidence & uncertainty detail")
    choices = {c["rule_id"]: c for c in r["candidates"]}
    selected = st.selectbox(
        "Inspect frozen rule",
        list(choices),
        key="rule_" + r["run_id"],
        format_func=lambda rid: (
            f"Rank #{choices[rid]['discovery_rank']} · {rid} · "
            f"{qualification_meta(choices[rid]['evidence']['qualification'])[0]} · "
            f"{conjunction(choices[rid]['conditions'])}"
        ),
    )
    _render_rule_detail(choices[selected], effect_floor_pp)


def main() -> None:
    st.set_page_config(page_title="P1A | Historical Trading Behaviour Diagnostics", layout="wide")
    inject_styles()
    render_hero()

    st.header("1 · Select & validate synthetic dataset")
    st.caption(REQUIRED_CSV_HINT)
    source = st.selectbox(
        "Dataset",
        [*SOURCES, "Upload standardized synthetic CSV"],
        index=None,
        placeholder="Select a fixture or upload a CSV",
    )

    content = filename = None
    if source in SOURCES:
        filename = SOURCES[source]
        st.caption(
            f"Loaded preset `{filename}` from `evaluation_v04/`. "
            "Preset identity is UI provenance only and is never passed to discovery, scoring, or reporting."
        )
        try:
            content = (FIXTURES / filename).read_bytes()
        except OSError:
            st.error("Fixture unavailable. Check the evaluation_v04 folder.")
    elif source:
        upload = st.file_uploader("Standardized synthetic trades · six-column CSV", type=["csv"])
        if upload is not None:
            content, filename = upload.getvalue(), upload.name
        else:
            st.info("Upload a standardized six-column synthetic CSV to run strict whole-file validation.")
    else:
        st.info("Select a synthetic example or upload a standardized CSV.")

    state = st.session_state
    identity = (source, filename, sha256(content).hexdigest() if content is not None else None)
    if state.get("identity") != identity:
        state.update(identity=identity, prepared=None, result=None, report=None)

    if content is not None and state.prepared is None:
        with st.spinner("Checking six required fields and +05:30 IST timestamps…"):
            try:
                state.prepared = p1a_interface.prepare(content)
            except Exception:
                st.error("Validation could not complete. Replace the file and retry.")
                return

    valid = False
    if state.prepared is not None:
        base, rows = state.prepared
        valid = base["analysis_status"] != "invalid_input"
        if valid:
            q = base["data_summary"]
            d1, d2, d3, d4 = st.columns(4)
            d1.metric("Dataset file", filename)
            d2.metric("Valid trades", f"{q['valid_rows']:,}", f"0 rejected · {q['timezone']} IST")
            d3.metric("IST session dates", f"{q['distinct_session_dates']}", f"{q['start_date']} to {q['end_date']}")
            d4.metric("Nonfatal warnings", f"{len(q['warnings'])}")
            for msg in q["warnings"]:
                st.warning(msg)
        else:
            st.error("Dataset rejected. No analysis was run.")
            st.caption("Strict whole-file rejection policy: fix all reported issues and re-upload the CSV.")
            st.table(format_validation_errors(base["validation_errors"]))

    st.header("2 · Run frozen discovery & held-out audit")
    if st.button("Analyze", type="primary", disabled=not valid):
        state.result = state.report = None
        with st.spinner("Discovering candidate rules and auditing frozen candidates on held-out IST dates…"):
            state.result = p1a_interface.execute(base, rows)

    r = state.result
    if r is None:
        st.caption(" ".join(LIMITS))
        return

    if r["analysis_status"] != "completed":
        err = r["error"]
        render_status_banner(f"Analysis could not complete ({err['code']})", err["message"], variant="error")
        st.error(err["code"] + " · " + err["message"])
        st.caption(" ".join(LIMITS))
        return

    try:
        p1a_interface.validate(r)
    except (TypeError, KeyError, ValueError):
        state.report = None
        render_status_banner(
            "Interface contract error (interface_contract_error)",
            "The analysis payload failed strict p1a.analysis-ui.v1 validation. Prior results and reports were cleared.",
            variant="error",
        )
        st.error("Interface contract error. Retry analysis.")
        st.caption(" ".join(LIMITS))
        return

    findings(r)

    st.header("6 · Evidence-grounded diagnostic report")
    st.caption(
        "Generated strictly from the validated `p1a.report-evidence.v1` packet for the current run ID. "
        "In this release UI, no live LLM call is configured and the deterministic fallback is labeled explicitly."
    )
    if st.button("Generate report"):
        with st.spinner("Preparing the explanation from audited evidence…"):
            state.report = generate_report(r)

    if state.report:
        p, report, outcome = state.report
        if report["run_id"] == r["run_id"]:
            st.write(LIVE if report["generator"] == "llm" else FALLBACK)
            st.caption(
                f"Live provider outcome · {outcome} · Run ID `{report['run_id']}` · "
                f"Verification `{report['verification_status']}` · Model `{report['model_id'] or 'none'}`"
                + (f" · Failure reason `{report['failure_reason']}`" if report.get("failure_reason") else "")
            )
            facts = {f["fact_id"]: f for f in p["facts"]}
            for section in report["sections"]:
                st.subheader(section["heading"])
                st.write(section["narrative"])
                if section["referenced_fact_ids"]:
                    st.table(
                        [
                            {
                                "Evidence": facts[i]["label"],
                                "Measured value": facts[i]["display_value"],
                                "Unit": facts[i]["unit"] or "—",
                                "Reference ID": i,
                            }
                            for i in section["referenced_fact_ids"]
                        ]
                    )
            with st.expander("Mandatory report disclosures included", expanded=False):
                for item in report["disclosures_included"]:
                    st.markdown(f"- {item}")

    st.divider()
    st.caption(" ".join(LIMITS))


main()
