from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo
from p1a_simulator.features import engineer_features

TZ=ZoneInfo("Asia/Kolkata")
def tr(i,e,x,g,f="0.00"):
    return {"trade_id":i,"entry_time":datetime.fromisoformat(e).replace(tzinfo=TZ),
            "exit_time":datetime.fromisoformat(x).replace(tzinfo=TZ),
            "position_value_inr":Decimal("10000.00"),"gross_pnl_inr":Decimal(g),
            "fees_inr":Decimal(f)}

def test_exact_60_minute_boundary_is_included():
    rows=[tr("A","2026-10-05T09:30:00","2026-10-05T09:40:00","1"),
          tr("B","2026-10-05T10:30:00","2026-10-05T10:40:00","1")]
    out={x["trade_id"]:x for x in engineer_features(rows)}
    assert out["B"]["prior_entries_60m"]==1

def test_same_instant_exit_is_not_completed_for_entry():
    rows=[tr("A","2026-10-05T09:00:00","2026-10-05T10:00:00","-10"),
          tr("B","2026-10-05T10:00:00","2026-10-05T10:10:00","1")]
    out={x["trade_id"]:x for x in engineer_features(rows)}
    assert out["B"]["prior_completed_loss_streak"]==0

def test_all_loss_simultaneous_exit_batch_adds_batch_size():
    rows=[tr("A","2026-10-05T09:00:00","2026-10-05T09:20:00","-1"),
          tr("B","2026-10-05T09:01:00","2026-10-05T09:20:00","-1"),
          tr("C","2026-10-05T09:21:00","2026-10-05T09:30:00","1")]
    out={x["trade_id"]:x for x in engineer_features(rows)}
    assert out["C"]["prior_completed_loss_streak"]==2

def test_breakeven_net_resets_streak_even_if_gross_positive():
    rows=[tr("A","2026-10-05T09:00:00","2026-10-05T09:10:00","-5"),
          tr("B","2026-10-05T09:11:00","2026-10-05T09:20:00","5","5"),
          tr("C","2026-10-05T09:21:00","2026-10-05T09:30:00","1")]
    out={x["trade_id"]:x for x in engineer_features(rows)}
    assert out["C"]["prior_completed_loss_streak"]==0
