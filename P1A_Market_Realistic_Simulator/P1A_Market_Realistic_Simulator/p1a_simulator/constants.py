from zoneinfo import ZoneInfo
IST = ZoneInfo("Asia/Kolkata")
RAW_COLUMNS = ("trade_id","entry_time","exit_time","position_value_inr","gross_pnl_inr","fees_inr")
ANALYSIS_COLUMNS = ("trade_id","entry_time","exit_time","session_date","entry_minute_of_day","prior_entries_60m","position_value_inr","prior_completed_loss_streak","holding_minutes","net_pnl_inr","net_return_pct","gross_pnl_inr","fees_inr")
