from .models import DataQualityReport
from collections import Counter

def build_quality_report(source, rows):
    warnings=[]
    for r in rows:
        n=r["_row"]; t=r["entry_time"]
        minute=t.hour*60+t.minute
        if minute < 555 or minute > 930: warnings.append(f"row {n}: entry outside suggested synthetic session 09:15–15:30 IST")
        if t.weekday() >= 5: warnings.append(f"row {n}: weekend trade; retained as valid data")
        if abs(r["net_return_pct"]) > 25: warnings.append(f"row {n}: unusually large absolute net return ({r['net_return_pct']:.4f}%)")
        if r["fees_inr"] > r["position_value_inr"]*Decimal("0.02"): warnings.append(f"row {n}: unusually high fees relative to position value")
    counts=Counter(r["entry_time"].date() for r in rows)
    for day,count in counts.items():
        if count>100: warnings.append(f"{day}: dense activity ({count} trades); retained for review")
    return DataQualityReport(str(source),len(rows),len(rows),warnings=sorted(set(warnings)))
from decimal import Decimal
