"""Lightweight, accessible CSS helpers for the P1A Streamlit dashboard."""
from __future__ import annotations

import html

import streamlit as st

_CSS = """
<style>
.p1a-hero {
    border: 1px solid #cbd5e1;
    border-left: 5px solid #0f766e;
    border-radius: 10px;
    padding: 1rem 1.25rem;
    background: #f8fafc;
    margin-bottom: 1rem;
}
.p1a-hero-title {
    font-size: 1.55rem;
    font-weight: 700;
    color: #0f172a;
    margin: 0 0 0.25rem 0;
    line-height: 1.25;
}
.p1a-hero-sub {
    font-size: 0.95rem;
    font-weight: 600;
    color: #0f766e;
    margin: 0 0 0.45rem 0;
}
.p1a-hero-note {
    font-size: 0.88rem;
    color: #334155;
    margin: 0;
}
.p1a-status-box {
    border-radius: 10px;
    padding: 0.9rem 1.1rem;
    margin: 0.75rem 0 1rem 0;
    border: 1px solid #cbd5e1;
}
.p1a-status-supported {
    background: #f0fdfa;
    border-color: #99f6e4;
    border-left: 5px solid #0f766e;
}
.p1a-status-nopattern {
    background: #fffbeb;
    border-color: #fde68a;
    border-left: 5px solid #b45309;
}
.p1a-status-error {
    background: #fef2f2;
    border-color: #fecaca;
    border-left: 5px solid #b91c1c;
}
.p1a-status-title {
    font-size: 1.02rem;
    font-weight: 700;
    color: #0f172a;
    margin: 0 0 0.2rem 0;
}
.p1a-status-body {
    font-size: 0.92rem;
    color: #1e293b;
    margin: 0;
}
.p1a-badge {
    display: inline-block;
    padding: 0.2rem 0.6rem;
    border-radius: 999px;
    font-size: 0.82rem;
    font-weight: 600;
    border: 1px solid transparent;
}
.p1a-badge-supported {
    background: #ccfbf1;
    color: #115e59;
    border-color: #5eead4;
}
.p1a-badge-tentative {
    background: #fef3c7;
    color: #92400e;
    border-color: #fcd34d;
}
.p1a-badge-not_supported {
    background: #f1f5f9;
    color: #334155;
    border-color: #cbd5e1;
}
.p1a-badge-neutral {
    background: #e2e8f0;
    color: #1e293b;
    border-color: #cbd5e1;
}
.p1a-panel-header {
    padding: 0.55rem 0.85rem;
    border-radius: 8px;
    margin-bottom: 0.6rem;
    font-weight: 700;
    font-size: 0.96rem;
}
.p1a-panel-discovery {
    background: #f1f5f9;
    border-left: 4px solid #475569;
    color: #0f172a;
}
.p1a-panel-heldout {
    background: #f0fdfa;
    border-left: 4px solid #0f766e;
    color: #0f172a;
}
.p1a-contrast-card {
    background: #f8fafc;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    padding: 0.65rem 0.85rem;
    margin-top: 0.45rem;
    font-size: 0.9rem;
    font-variant-numeric: tabular-nums;
}
.p1a-report-section {
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 0.85rem 1rem;
    background: #ffffff;
    margin-bottom: 0.75rem;
}
@media (max-width: 768px) {
    .p1a-hero-title { font-size: 1.3rem; }
}
</style>
"""


def inject_styles() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)


def render_hero() -> None:
    st.markdown(
        """
        <div class="p1a-hero" role="banner">
          <div class="p1a-hero-title">P1A · Historical Trading Behaviour Diagnostics</div>
          <div class="p1a-hero-sub">Synthetic historical data · Associations, not causes · Not trading advice</div>
          <p class="p1a-hero-note">
            Retrospective diagnostic only: <code>holding_minutes</code> is observed only after trade close,
            and <code>net_return_pct</code> is not risk-adjusted. Discovery selection and held-out audits remain strictly separated.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_status_banner(title: str, body: str, variant: str = "nopattern") -> None:
    css_class = {
        "supported": "p1a-status-supported",
        "nopattern": "p1a-status-nopattern",
        "error": "p1a-status-error",
    }.get(variant, "p1a-status-nopattern")
    st.markdown(
        f"""
        <div class="p1a-status-box {css_class}" role="status">
          <div class="p1a-status-title">{html.escape(title)}</div>
          <p class="p1a-status-body">{html.escape(body)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_badge(label: str, variant: str) -> str:
    safe_variant = variant if variant in {"supported", "tentative", "not_supported", "neutral"} else "neutral"
    return f'<span class="p1a-badge p1a-badge-{safe_variant}">{html.escape(label)}</span>'
