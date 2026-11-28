"""Lightweight, accessible CSS helpers for the P1A Streamlit dashboard."""
from __future__ import annotations

import html

import streamlit as st

_CSS = """
<style>
.stMainBlockContainer {max-width:1550px;padding-top:3rem;padding-bottom:3rem}
.stApp {background:#100f18;color:#f3eef5}
h1,h2,h3,.p1a-hero-title {font-family:Georgia,serif!important;font-weight:500!important}
[data-testid="stVerticalBlockBorderWrapper"],[data-testid="stVerticalBlock"][class*="border"] {border-color:#393243!important}
div[data-testid="stVerticalBlock"]:has(>div>div>div[data-testid="stHeadingWithActionElements"]) {min-width:0}
.p1a-hero {border-bottom:1px solid #393243;padding:.4rem 0 .8rem}
.p1a-hero-title {font-size:clamp(1.8rem,3vw,2.7rem);line-height:1.15}
.p1a-hero-sub {color:#efa0bd;letter-spacing:.08em;font-size:.83rem;margin-bottom:.35rem}
.p1a-hero-note,.p1a-status-body {color:#cbc0d2;font-size:.9rem;margin:.4rem 0}
.p1a-badge,.p1a-panel-header {background:#52366F;color:white;padding:.25rem .55rem;border-radius:4px}
.p1a-contrast-card,.p1a-status-box {background:#241e2c;border-left:3px solid #C23E73;padding:.7rem}
</style>
"""


def inject_styles() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)


def render_hero() -> None:
    st.markdown(
        """
        <div class="p1a-hero" role="banner">
          <div class="p1a-hero-sub">P1A　/　Research workspace</div>
          <div class="p1a-hero-title">Trading behaviour diagnostics</div>
          <p class="p1a-hero-note">Synthetic closed trades · Retrospective associations only · No trading advice.
          Holding duration is known after close. Returns are not risk-adjusted.</p>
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
