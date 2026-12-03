from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

def engineer_features(rows):
    ordered = sorted(rows, key=lambda r:(r["entry_time"],r["trade_id"]))
    by_entry, exits = defaultdict(list), defaultdict(list)
    for r in ordered:
        net = (r["gross_pnl_inr"] - r["fees_inr"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        r["net_pnl_inr"] = net
        r["net_return_pct"] = Decimal(100) * net / r["position_value_inr"]
        r["session_date"] = r["entry_time"].date().isoformat()
        r["entry_minute_of_day"] = Decimal(r["entry_time"].hour*60+r["entry_time"].minute) + Decimal(r["entry_time"].second)/Decimal(60)
        r["holding_minutes"] = Decimal(str((r["exit_time"]-r["entry_time"]).total_seconds()))/Decimal(60)
        by_entry[r["entry_time"]].append(r)
        exits[r["exit_time"]].append(net)
    exit_times = sorted(exits); ei=0; streak=0
    history = defaultdict(list)
    for t in sorted(by_entry):
        while ei < len(exit_times) and exit_times[ei] < t:
            batch = exits[exit_times[ei]]
            streak = streak + len(batch) if all(x < 0 for x in batch) else 0
            ei += 1
        prior = history[t.date()]
        cutoff = t - timedelta(minutes=60)
        freq = sum(cutoff <= x < t for x in prior)
        for r in by_entry[t]:
            r["prior_entries_60m"] = freq
            r["prior_completed_loss_streak"] = streak
        prior.extend([t] * len(by_entry[t]))
    return ordered
