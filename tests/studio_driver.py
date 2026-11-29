"""Drive the real custom-component widget through Streamlit AppTest."""
import json
from uuid import uuid4

from streamlit.proto.WidgetStates_pb2 import WidgetStates


def dispatch(app, action, **kwargs):
    event = dict(action=action, epoch=app.session_state["studio"]["epoch"], id=str(uuid4()), **kwargs)
    widgets = WidgetStates()
    widgets.widgets.add(id=app.get("component_instance")[0].proto.id, json_value=json.dumps(event))
    # AppTest has no high-level setter for a custom component's JSON value.
    app._run(widget_state=widgets)
    assert not app.exception, app.exception
    return app.session_state["studio"]
