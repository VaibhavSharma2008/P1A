"""Launch with python -m streamlit run dashboard.py."""
from hashlib import sha256
from pathlib import Path

import streamlit as st

from p1a.interface import LIMITS, execute, prepare, validate
from p1a.report import FALLBACK, LIVE, conjunction, generate_report, number

FIXTURES = Path(__file__).resolve().parent / "evaluation_v04"
SOURCES = {"Injected synthetic fixture": "injected_patterns.csv", "Return-null synthetic fixture": "null_patterns.csv"}


def evidence_detail(c):
    bars = []
    for side, heading in [("discovery", "Discovery · rule selection"), ("held_out", "Held-out · frozen rule audit")]:
        st.subheader(heading)
        part = c[side]
        table = []
        for group in ("matching", "complement"):
            g = part[group]
            table.append({"Trades in group":group.title(), "Count":g["trades"], "IST dates":g["session_dates"],
                          "Mean return (%)":number(g["mean_return_pct"]), "Mean P&L (₹ per trade)":number(g["mean_net_pnl_inr"],2)})
            bars.append({"Partition":side.replace("_"," ").title(), "Group":group.title(), "Return":g["mean_return_pct"]})
        st.table(table)
        st.write(f"Matching minus complement · {number(part['delta_return_pp'])} pp · ₹{number(part['delta_mean_net_pnl_inr'],2)} per trade")
    st.vega_lite_chart({"data":{"values":bars},"mark":"bar","encoding":{
        "x":{"field":"Partition","type":"nominal"}, "xOffset":{"field":"Group"},
        "y":{"field":"Return","type":"quantitative","title":"Mean net return (%)"},
        "color":{"field":"Group","type":"nominal"}}})
    e = c["evidence"]
    ci = e["held_out_return_ci"]
    st.subheader("Held-out mean return difference")
    st.caption("Nominal, unadjusted 95% interval · whole IST dates resampled · zero marks equal group means.")
    if ci["status"] == "estimable":
        st.write(f"{number(c['held_out']['delta_return_pp'])} pp · interval [{number(ci['lower_pp'])}, {number(ci['upper_pp'])}] pp")
        st.vega_lite_chart({"height":70,"data":{"values":[{"low":ci["lower_pp"],"high":ci["upper_pp"],
                    "estimate":c["held_out"]["delta_return_pp"],"zero":0}]},"layer":[
            {"mark":{"type":"rule","color":"gray","strokeDash":[3,3]},"encoding":{"x":{"field":"zero","type":"quantitative"}}},
            {"mark":{"type":"rule","strokeWidth":3},"encoding":{"y":{"value":32},"x":{"field":"low","type":"quantitative","title":"Difference (pp)"},"x2":{"field":"high"}}},
            {"mark":{"type":"point","filled":True,"size":110},"encoding":{"y":{"value":32},"x":{"field":"estimate","type":"quantitative"}}}]})
    else:
        st.write("CI not estimable · "+ci["reason"])
    st.caption(f"{ci['valid_resamples']} of {ci['resamples_requested']} valid resamples.")
    st.table([{"Qualification":e["qualification"],"Nonzero directions agree":e["direction_consistent"],
               "Count and date gates passed":e["support_gates_passed"],"Magnitude gate passed":e["magnitude_gate_passed"],
               "Unmet gates":", ".join(e["reason_codes"]) or "None"}])


def findings(r):
    st.header("Analysis overview")
    st.write(r["null_result"]["message"])
    st.table([{"Partition":side.replace("_"," ").title(),"Trades":s["trades"],"IST dates":s["session_dates"],
               "First date":s["start_date"],"Last date":s["end_date"]} for side in ("discovery","held_out")
              for s in [r["split_summary"][side]]])
    st.write(f"{r['aggregate']['audited_count']} audited · {r['aggregate']['held_out_supported_count']} held-out supported")
    if not r["candidates"]:
        st.info("No eligible multi-behaviour rules reached the audit.")
        return
    st.subheader("Candidates in discovery rank order")
    st.table([{"Rank":c["discovery_rank"],"Rule":conjunction(c["conditions"]),
               "Discovery matches":c["discovery"]["matching"]["trades"],"Held-out matches":c["held_out"]["matching"]["trades"],
               "Held-out difference (pp)":number(c["held_out"]["delta_return_pp"]),
               "Qualification":c["evidence"]["qualification"],"Unmet gates":", ".join(c["evidence"]["reason_codes"]) or "None"}
              for c in r["candidates"]])
    choices = {c["rule_id"]:c for c in r["candidates"]}
    selected = st.selectbox("Inspect frozen rule", list(choices), key="rule_"+r["run_id"])
    st.write(conjunction(choices[selected]["conditions"]))
    evidence_detail(choices[selected])


def main():
    st.set_page_config(page_title="P1A | Historical Trading Behaviour Diagnostics", layout="wide")
    st.title("Historical Trading Behaviour Diagnostics")
    st.caption("P1A · Synthetic historical data · Associations, not causes · No trading advice")
    st.write("Holding duration is observed after close. Returns are not risk-adjusted.")
    source = st.selectbox("Dataset", [*SOURCES, "Upload standardized synthetic CSV"],index=None,
                          placeholder="Select a fixture or upload a CSV")
    content = filename = None
    if source in SOURCES:
        filename = SOURCES[source]
        try:
            content = (FIXTURES / filename).read_bytes()
        except OSError:
            st.error("Fixture unavailable. Check the evaluation_v04 folder.")
    elif source:
        upload = st.file_uploader("Standardized synthetic trades · six-column CSV", type=["csv"])
        if upload is not None:
            content, filename = upload.getvalue(), upload.name
    state = st.session_state
    identity = (source, filename, sha256(content).hexdigest() if content is not None else None)
    if state.get("identity") != identity:
        state.update(identity=identity, prepared=None, result=None, report=None)
    if content is not None and state.prepared is None:
        with st.spinner("Validating fields and historical timestamps…"):
            try:
                state.prepared = prepare(content)
            except Exception:
                st.error("Validation could not complete. Replace the file and retry.")
                return
    valid = False
    if state.prepared is not None:
        base, rows = state.prepared
        valid = base["analysis_status"] != "invalid_input"
        if valid:
            q = base["data_summary"]
            st.write(f"{filename} · {q['valid_rows']} valid trades · {q['start_date']} to {q['end_date']} IST · {len(q['warnings'])} warnings")
            for msg in q["warnings"]:
                st.warning(msg)
        else:
            st.error("Dataset rejected. No analysis was run.")
            st.table(base["validation_errors"])
    if st.button("Analyze", type="primary", disabled=not valid):
        state.result = state.report = None
        with st.spinner("Discovering rules and auditing frozen candidates on held-out dates…"):
            state.result = execute(base, rows)
    r = state.result
    if r is None:
        return
    if r["analysis_status"] != "completed":
        st.error(r["error"]["code"]+" · "+r["error"]["message"])
        return
    try:
        validate(r)
    except (TypeError, KeyError, ValueError):
        state.report = None
        st.error("Interface contract error. Retry analysis.")
        return
    findings(r)
    st.header("Diagnostic report")
    if st.button("Generate report"):
        with st.spinner("Preparing the explanation from audited evidence…"):
            state.report = generate_report(r)
    if state.report:
        p, report, outcome = state.report
        if report["run_id"] == r["run_id"]:
            st.write(LIVE if report["generator"] == "llm" else FALLBACK)
            st.caption("Live provider outcome · "+outcome)
            facts = {f["fact_id"]:f for f in p["facts"]}
            for section in report["sections"]:
                st.subheader(section["heading"])
                st.write(section["narrative"])
                st.table([{"Evidence":facts[i]["label"],"Measured value":facts[i]["display_value"],
                           "Reference":i} for i in section["referenced_fact_ids"]])
    st.caption(" ".join(LIMITS))


main()
