"""Midnight Berry charts drawn from validated trades and frozen candidate evidence."""
from collections import defaultdict
from statistics import fmean, quantiles

import altair as alt
import streamlit as st

from p1a.analysis import matches

BLUE, PURPLE, PLUM, ROSE = "#1D356D", "#52366F", "#86396E", "#C23E73"
PINK, LILAC = "#f39cbf", "#ae99d3"


def source(records):
    return alt.Chart(alt.Data(values=records))


def draw(chart, height):
    chart = (chart.properties(height=height, background="transparent")
             .configure_view(stroke=None)
             .configure_axis(labelColor="#d1c8d7", titleColor="#c6bdce", gridColor="#35303e",
                             domain=False, tickColor="#51485a", labelFontSize=12, titleFontWeight="normal")
             .configure_legend(labelColor="#ded7e5", titleColor="#ded7e5"))
    st.altair_chart(chart, width="stretch", theme=None)


def session_totals(rows):
    totals = defaultdict(float)
    for row in rows:
        totals[row["session_date"]] += row["net_pnl_inr"]
    cumulative = 0
    result = []
    for i, (date, pnl) in enumerate(sorted(totals.items()), 1):
        cumulative += pnl
        result.append(dict(session=i, date=date, realized=cumulative))
    return result


def card(title, subtitle):
    st.subheader(title)
    st.caption(subtitle)


def timeline(rows, split):
    points = session_totals(rows)
    card("Cumulative realized net P&L", f"₹{points[-1]['realized']:,.2f} after fees · all {len(points)} session closes")
    base = source(points).encode(
        x=alt.X("session:Q", title="Trading session", axis=alt.Axis(tickMinStep=1), scale=alt.Scale(domain=[1, len(points)], nice=False)),
        y=alt.Y("realized:Q", title="Cumulative P&L (₹)"),
        tooltip=["date:N", "session:Q", alt.Tooltip("realized:Q", title="Net P&L (₹)", format=",.2f")])
    boundary = source([dict(boundary=split["discovery"]["session_dates"] + .5)]).mark_rule(
        color=LILAC, strokeDash=[4, 4]).encode(x="boundary:Q")
    draw(base.mark_area(color=PLUM, opacity=.28) + base.mark_line(color=PINK, strokeWidth=2.5)
         + boundary + base.mark_point(size=55, opacity=0), 175)
    st.caption(f"Discovery through {split['discovery']['end_date']}   ·   Held-out from {split['held_out']['start_date']}")


def partition(split):
    card("Chronological partition", "Share of trades · split by complete IST dates")
    data = [dict(part=name, trades=split[key]["trades"], sessions=split[key]["session_dates"])
            for key, name in [("discovery", "Discovery"), ("held_out", "Held-out")]]
    total = sum(p["trades"] for p in data)
    ring = source(data).mark_arc(innerRadius=49, outerRadius=64).encode(
        theta="trades:Q", color=alt.Color("part:N", scale=alt.Scale(range=[PURPLE, ROSE]), legend=None),
        tooltip=["part:N", "trades:Q", "sessions:Q"])
    label = source([{"total": f"{total:,}"}]).mark_text(color="#f4eff5", fontSize=23).encode(text="total:N")
    draw(ring + label, 141)
    for p in data:
        st.caption(f"{p['part']} · {p['trades']:,} trades ({p['trades']/total:.1%}) · {p['sessions']} sessions")


def effects(candidates, forest):
    card("Uncertainty by rule" if forest else "Held-out return differences",
         "Nominal 95% whole-session bootstrap CI · pp" if forest else "Matching minus complement · percentage points")
    data = []
    notes = []
    for c in candidates:
        ci = c["evidence"]["held_out_return_ci"]
        v = c["held_out"]["delta_return_pp"]
        if v is None or (forest and ci["status"] != "estimable"):
            notes.append(c["rule_id"] + " · " + (ci.get("reason") or "difference unavailable"))
        if v is not None:
            data.append(dict(rule=c["rule_id"], value=v, lower=ci["lower_pp"], upper=ci["upper_pp"]))
    if data:
        base = source(data).encode(y=alt.Y("rule:N", title=None, sort=[c["rule_id"] for c in candidates]),
                                  tooltip=["rule:N", alt.Tooltip("value:Q", title="Difference (pp)", format="+.3f"),
                                           alt.Tooltip("lower:Q", title="Lower CI (pp)", format="+.3f"),
                                           alt.Tooltip("upper:Q", title="Upper CI (pp)", format="+.3f")])
        x = alt.X("value:Q", title="Mean return difference (pp)", scale=alt.Scale(zero=True))
        zero = source([dict(zero=0)]).mark_rule(color="#b6aabb").encode(x="zero:Q")
        if forest:
            whisker = base.transform_filter("isValid(datum.lower) && isValid(datum.upper)").mark_rule(
                color=LILAC, strokeWidth=3).encode(x=alt.X("lower:Q",title="Mean return difference (pp)"), x2="upper:Q")
            draw(zero + whisker + base.mark_circle(size=90, color=PINK, opacity=1).encode(x=x), 115)
        else:
            draw(zero + base.mark_bar(size=16).encode(x=x, color=alt.condition(
                alt.datum.value < 0, alt.value(LILAC), alt.value(ROSE))), 115)
    else:
        st.caption("No audited return differences available.")
    for note in notes:
        st.caption(note)


def heatmap(discovery):
    card("Behaviour interaction", "Exploratory discovery mean net return (%) · blue below zero, plum above · n = trades")
    cells = defaultdict(list)
    for r in discovery:
        cells[min(2, r["prior_completed_loss_streak"]), min(3, r["prior_entries_60m"])].append(r["net_return_pct"])
    data = []
    for i in range(3):
        for j in range(4):
            v = cells[i, j]
            avg = fmean(v) if v else None
            data.append(dict(streak=["0","1","2+"][i], entries=["0","1","2","3+"][j],
                             mean=avg, label=f"{avg:+.2f}%" if v else "—", count=f"n = {len(v)}"))
    base = source(data).encode(x=alt.X("entries:O", title="Prior entries in 60 minutes"),
                               y=alt.Y("streak:O", title="Prior completed loss streak"),
                               tooltip=[alt.Tooltip("streak:N", title="Prior loss streak"),
                                        alt.Tooltip("entries:N", title="Prior entries (60 min)"),
                                        alt.Tooltip("label:N", title="Mean net return"),
                                        alt.Tooltip("count:N", title="Sample size")])
    peak = max(abs(cell["mean"] or 0) for cell in data) or 1
    tiles = base.mark_rect(stroke="#201c28", strokeWidth=3).encode(color=alt.condition(
        "isValid(datum.mean)", alt.Color("mean:Q", scale=alt.Scale(domain=[-peak,0,peak],
        range=[BLUE,"#302738",PLUM]), legend=None), alt.value("#22202a")))
    draw(tiles + base.mark_text(dy=-8,color="white",fontSize=13).encode(text="label:N")
         + base.mark_text(dy=9,color="#eee7f0").encode(text="count:N"), 195)


def distribution(discovery, held, candidate):
    if candidate is None:
        st.caption("No frozen candidate available for a matching group.")
        return
    rule = [(c["feature"],c["operator"],c["threshold"]) for c in candidate["conditions"]]
    data = []
    for side, rows in [("Discovery",discovery),("Held-out",held)]:
        groups = {True: [], False: []}
        for r in rows:
            groups[matches(rule,r)].append(r["net_return_pct"])
        for match, values in groups.items():
            group = "matching" if match else "complement"
            if not values:
                st.caption(f"{side} {group} · 0 trades")
                continue
            q1, med, q3 = quantiles(values, method="inclusive") if len(values)>1 else values*3
            data.append(dict(group=f"{side} · {group} ({len(values)})", low=min(values), high=max(values),
                             q1=q1, median=med, q3=q3, matching=match))
    base = source(data).encode(y=alt.Y("group:N",title=None,axis=alt.Axis(labelLimit=210),sort=[g["group"] for g in data]),
                               tooltip=["group:N","low:Q","q1:Q","median:Q","q3:Q","high:Q"])
    whisker = base.mark_rule(color=LILAC).encode(x=alt.X("low:Q",title="Net return (%)"),x2="high:Q")
    box = base.mark_bar(size=16).encode(x="q1:Q",x2="q3:Q",color=alt.condition(
        alt.datum.matching, alt.value(ROSE), alt.value(PURPLE)))
    draw(whisker + box + base.mark_tick(color="white",size=18,thickness=2).encode(x="median:Q"), 146)
