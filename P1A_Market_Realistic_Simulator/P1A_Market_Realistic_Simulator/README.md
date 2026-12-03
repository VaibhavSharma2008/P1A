# P1A Market-Realistic Synthetic Trade Simulator

Standalone Python simulator and strict data-engineering pipeline.

## Approved raw CSV schema
Exactly these six names (column order may vary): `trade_id`, `entry_time`, `exit_time`, `position_value_inr`, `gross_pnl_inr`, `fees_inr`.

Each row is one fully closed intraday round trip. Timestamps must be ISO 8601 with explicit `+05:30`, second precision. Exit must be later than entry and on the same IST date. Monetary values are finite decimal rupees with at most two fractional digits. Position value > 0; fees >= 0. No partial row repair or dropping: any fatal error rejects the whole file.

## Derived fields
`session_date`, `entry_minute_of_day`, `prior_entries_60m`, `prior_completed_loss_streak`, `holding_minutes`, `net_pnl_inr`, `net_return_pct`.

`net_pnl_inr = gross_pnl_inr - fees_inr`
`net_return_pct = 100 * net_pnl_inr / position_value_inr`

Uses Decimal for monetary arithmetic. `fees_inr` is already the total charge; never subtract twice.

## Setup (Windows PowerShell)
```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Generate data
```powershell
.\.venv\Scripts\python.exe generate_data.py generate
```
Creates `data/input/injected_patterns.csv`, `data/input/null_patterns.csv`, and offline-only `manifests/synthetic_truth.json`. Defaults: 80 weekday sessions, 12–19 trades/session. Custom options: `--seed`, `--sessions`, `--min-trades`, `--max-trades`.

## Process raw CSV
```powershell
.\.venv\Scripts\python.exe generate_data.py process data/input/injected_patterns.csv --output data/output/injected_engineered.csv --report data/output/quality_report.json
```
Python interface:
```python
from p1a_simulator import load_and_engineer
trades_table, data_quality_report = load_and_engineer("data/input/injected_patterns.csv")
```
Fatal validation raises `DataValidationError`; no partial table is returned.

## Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## Semantics
- Frequency is same-date entries in `[t-60m, t)`. Earlier entries count even if positions remain open. Simultaneous entries share the same pre-entry state.
- Loss streak uses only exits strictly before focal entry. Net loss is `< 0`; zero or positive resets streak. Streak continues across dates.
- Equal-time exits form one batch: all-loss batch adds its count; any non-loss resets to zero.
- `holding_minutes` is post-close information, not known at entry.
- Output sorted by `(entry_time, trade_id)`.
- Overlap, simultaneous entries/exits, unsorted input, zero fees and breakeven outcomes are valid.
- Warnings never automatically exclude valid rows.

## Synthetic realism and limitations
Generator includes non-uniform intraday entry intensity, overlapping positions, lognormal holding durations, varied position values, stochastic direction, heavy-tailed minute innovations, volatility clustering/regime shifts, intraday volatility shape and rare jumps. Injected and null conditions are generated separately with reproducible seeds. Null net percentage returns are independent of behavioural features; rupee P&L will still mechanically scale with position value. Generator truth is isolated in the manifest and must not enter ML discovery inputs.

This is a stylized synthetic training environment, not calibrated exchange tick/order-book data, verified broker fills, or a validated model of actual market execution. Do not claim real-market generalization from synthetic results alone.
