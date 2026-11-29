"""Run-scoped Streamlit actions for the Motion Studio component."""
from pathlib import Path

import streamlit.components.v1 as components

from p1a import interface
from p1a.report import generate_report
from p1a.ui.formatting import format_validation_errors
from p1a.ui.studio_data import history

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = {"injected": "injected_patterns.csv", "null": "null_patterns.csv"}
studio = components.declare_component("motion_studio", path=str(Path(__file__).with_name("studio")))


def initial():
    return dict(epoch=0, result=None, history=None, report=None, error=None)


def apply(state, event):
    """Acknowledge each client revision once; reject stale actions after reruns."""
    if not isinstance(event, dict) or event.get("epoch") != state["epoch"] or not event.get("id"):
        return False
    action = event.get("action")
    if action == "report":
        result = state["result"]
        if not result or event.get("run_id") != result["run_id"] or state["report"]:
            return False
        packet, report, _ = generate_report(result, model_id="")
        if report["run_id"] != result["run_id"] or packet["run_id"] != result["run_id"]:
            raise ValueError("Report belongs to a different analysis.")
        state["report"] = dict(run_id=report["run_id"], sections=report["sections"],
                               disclosures=report["disclosures_included"],
                               facts={fact["fact_id"]: fact for fact in packet["facts"]})
    elif action in ("change", "analyze"):
        state.update(result=None, history=None, report=None, error=None)
        if action == "analyze":
            analyze(state, event)
    else:
        return False
    state["epoch"] += 1
    return True


def analyze(state, event):
    source = event.get("source")
    if source in FIXTURES:
        content = (ROOT / "evaluation_v04" / FIXTURES[source]).read_bytes()
    elif source == "upload" and isinstance(event.get("csv"), str):
        content = event["csv"].encode("utf-8")
    else:
        state["error"] = "Select a synthetic fixture or upload a six-column CSV."
        return
    base, rows = interface.prepare(content)
    if base["analysis_status"] == "invalid_input":
        errors = format_validation_errors(base["validation_errors"])
        state["error"] = "Dataset rejected. No analysis was run.\n" + "\n".join(
            f"{e['Row']} · {e['Field']} · {e['Reason']}" for e in errors)
        return
    result = interface.execute(base, rows)
    if result["analysis_status"] != "completed":
        state["error"] = "{code} · {message}".format(**result["error"])
        return
    try:
        data = history(result, rows, source)
    except (KeyError, TypeError, ValueError):
        state["error"] = "Interface contract error. Analysis and report cleared."
        return
    state.update(result=result, history=data)
