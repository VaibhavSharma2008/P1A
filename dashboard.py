"""Streamlit entry point for P1A Motion Studio."""
import streamlit as st

from p1a.ui import studio_host


def main():
    st.set_page_config(page_title="P1A | Motion Studio", layout="wide", initial_sidebar_state="collapsed")
    st.html("""<style>
    [data-testid="stMainBlockContainer"] {padding:0;max-width:none}
    [data-testid="stHeader"] {display:none}
    iframe[title$="motion_studio"] {display:block;width:100%;height:100dvh;border:0}
    </style>""")
    if "studio" not in st.session_state:
        st.session_state.studio = studio_host.initial()
    state = st.session_state.studio
    action = studio_host.studio(history=state["history"], report=state["report"],
                                epoch=state["epoch"], error=state["error"],
                                key="motion-studio", default=None)
    try:
        changed = studio_host.apply(state, action)
    except (OSError, ValueError, UnicodeError):
        state.update(result=None, history=None, report=None,
                     error="Could not read or verify this history. Select it again to retry.")
        state["epoch"] += 1
        changed = True
    if changed:
        st.rerun()


main()
