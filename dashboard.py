"""Launch with python -m streamlit run dashboard.py."""
from __future__ import annotations

import html
import json
from p1a.ui import berry
from hashlib import sha256
from pathlib import Path

import streamlit as st

from p1a import interface as p1a_interface
from p1a.interface import LIMITS
from p1a.report import FALLBACK, LIVE, generate_report
from p1a.ui.charts import build_heldout_ci_chart, build_partition_comparison_chart
from p1a.ui.formatting import (
    format_ci_summary,
    format_condition_rows,
    format_gate_rows,
    format_inr_per_trade,
    format_pp,
    format_partition_rows,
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

    with st.container():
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
            f'<span style="color:#c3b8cb;font-size:0.84rem;">Contrast status: {html.escape(disc_reasons)}</span></div>',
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
            f'<span style="color:#c3b8cb;font-size:0.84rem;">Contrast status: {html.escape(held_reasons)}</span></div>',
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


def findings(r, rows):
    split = r["split_summary"]
    discovery = [row for row in rows if row["session_date"] <= split["discovery"]["end_date"]]
    held = [row for row in rows if row["session_date"] >= split["held_out"]["start_date"]]
    candidates = r["candidates"]
    aggregate = r["aggregate"]
    supported = aggregate["held_out_supported_count"]
    summary = f"**{supported} of {len(candidates)} audited rules held-out supported**"
    if st.session_state.identity[0] == "Injected synthetic fixture":
        try:
            score = json.loads((FIXTURES / "offline/scorecard.json").read_text(encoding="utf-8"))
            if r["dataset_id"] == score["injected"]["sha256"]:
                injections = score["injections"].values()
                recovered = sum(item["recovered"] for item in injections)
                summary += f"　·　 Archived injection recovery: **{recovered} of {len(injections)}**"
        except (OSError, KeyError, ValueError):
            st.warning("Archived injection recovery scorecard unavailable.")
    st.markdown(summary)
    if r["null_result"]["active"]:
        st.info(r["null_result"]["message"])
    left, right = st.columns([1.85, 1])
    with left.container(border=True):
        berry.timeline(rows, split)
    with right.container(border=True):
        berry.partition(split)
    left, right = st.columns(2)
    with left.container(border=True):
        berry.effects(candidates, forest=False)
    with right.container(border=True):
        berry.effects(candidates, forest=True)
    left, right = st.columns(2)
    with left.container(border=True):
        berry.heatmap(discovery)
    with right.container(border=True):
        berry.card("Net return distribution", "Quartile box and median · whiskers span observed min–max")
        selected = None
        if candidates:
            options = {c["rule_id"]: c for c in candidates}
            selected = options[st.selectbox("Distribution & evidence rule", list(options), key="rule_" + r["run_id"])]
        berry.distribution(discovery, held, selected)

    st.header("Diagnostic evidence")
    if not candidates:
        st.info("No eligible multi-behaviour rules satisfied the discovery gates (`no_eligible_rules`).")
    else:
        for col, c in zip(st.columns(len(candidates)), candidates):
            with col.container(border=True):
                st.markdown(f"**{c['rule_id']}** · {qualification_meta(c['evidence']['qualification'])[0]}")
                st.caption(format_reason_summary(c["evidence"]["reason_codes"]) if c["evidence"]["reason_codes"] else "All frozen support gates met.")
        with st.expander("Detailed partition evidence · " + selected["rule_id"]):
            _render_rule_detail(selected, 0.20 * r["method"]["sigma_discovery_return_pct"])
    with st.expander("Method and limitations"):
        st.write(r["method"])
        st.write(" ".join(LIMITS))


def main() -> None:
    st.set_page_config(page_title="P1A | Historical Trading Behaviour Diagnostics", layout="wide")
    inject_styles()
    render_hero()

    controls, action = st.columns([4, 1], vertical_alignment="bottom")
    source = controls.selectbox(
        "Dataset",
        [*SOURCES, "Upload standardized synthetic CSV"],
        index=None,
        placeholder="Select a fixture or upload a CSV",
    )

    content = filename = None
    if source in SOURCES:
        filename = SOURCES[source]
        try:
            content = (FIXTURES / filename).read_bytes()
        except OSError:
            st.error("Fixture unavailable. Check the evaluation_v04 folder.")
    elif source:
        st.caption(REQUIRED_CSV_HINT)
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
            st.caption(f"{q['valid_rows']:,} validated trades · {q['distinct_session_dates']} IST sessions · {q['start_date']} to {q['end_date']}")
            if q["warnings"]:
                with st.expander(f"Validation notes · {len(q['warnings'])}"):
                    for msg in q["warnings"]:
                        st.warning(msg)
        else:
            st.error("Dataset rejected. No analysis was run.")
            st.caption("Strict whole-file rejection policy: fix all reported issues and re-upload the CSV.")
            st.table(format_validation_errors(base["validation_errors"]))

    if action.button("Analyze", type="primary", disabled=not valid):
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

    findings(r, rows)

    st.header("Evidence-grounded report")
    st.caption(
        "Generated strictly from the validated `p1a.report-evidence.v1` packet for the current run ID. "
        "Verified provider output or labeled deterministic fallback."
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
                    with st.expander("Referenced evidence · " + section["heading"]):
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
