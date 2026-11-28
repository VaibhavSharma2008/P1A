# P1A · Historical Trading Behaviour Diagnostics

This is a local, synthetic-data-only diagnostic prototype. It finds exploratory associations with historical net percentage returns; it does **not** forecast prices, provide trading advice, connect to brokers, execute orders, or monitor markets.

## Start the local dashboard

From the repository root in PowerShell, use Python 3.12 and the project virtual environment.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m streamlit run dashboard.py --server.address 127.0.0.1
```

Select a scored synthetic fixture or upload a standardized six-column CSV. Select **Analyze** to audit the frozen rules, choose a rule to inspect its partition comparisons, then select **Generate report**. Input changes clear prior findings and reports. Each analysis receives a fresh run ID. File processing and bootstrap calculations run locally.

The report defaults to **Rule-based report · offline fallback · not AI-generated**. Only the two frozen synthetic CSV fingerprints are eligible for optional server-side Gemini reporting. The existing Generate report button invokes the adapter once per click. Other uploads stay local.

For a future authorized free-tier smoke test, privately configure the server environment with `GEMINI_API_KEY`. The allowlisted default for `P1A_GEMINI_MODEL` is `gemini-3.5-flash-lite`. Verify the key's actual project has no billing risk, free quota and structured output access before setting `P1A_GEMINI_FREE_TIER_VERIFIED=1`. Set `P1A_GEMINI_LIVE_AUTHORIZED=1` only for the separately approved request. In that environment the following command invokes the report once on the null fixture and prints only its verification outcome. Remove the authorization setting immediately afterward. An SDK timeout or rejection produces the offline report without retry.

```powershell
python -c "from pathlib import Path; from p1a.interface import prepare,execute; from p1a.report import generate_report; print(generate_report(execute(*prepare(Path('evaluation_v04/null_patterns.csv').read_bytes())))[2])"
```

## Run tests and offline evaluation

```powershell
.venv\Scripts\python -m unittest discover -v
.venv\Scripts\python -m p1a.cli analyze evaluation_v04/injected_patterns.csv
.venv\Scripts\python -m p1a.cli analyze evaluation_v04/null_patterns.csv
```

`data/injected_patterns.csv` and `data/null_patterns.csv` contain exactly the approved six raw fields. `data/synthetic_truth.json` is deliberately isolated: the discovery package never reads it.

## Implemented contract

- Strict whole-file validation, explicit `+05:30` timestamps, no overnight positions, and actionable errors.
- The six required column names can occur in any order. Diagnostic warnings flag positions ≥ ₹1,000,000, absolute net return ≥ 10%, fees ≥ ₹1,000 or ≥ 1% of position value, and a peak of ≥ 10 concurrent open positions. Overlap uses [entry, exit). Weekend and outside-session warnings remain visible. These heuristics only annotate data quality.
- Deterministic, row-order-independent fields: `session_date`, `entry_minute_of_day`, `prior_entries_60m`, `prior_completed_loss_streak`, `holding_minutes`, `net_pnl_inr`, `net_return_pct`.
- Same-date `[t-60m,t)` entry frequency, strict-before-entry completion state, cross-date loss streaks, and unordered simultaneous-exit batch semantics.
- Whole-IST-date chronological discovery/holdout split, discovery-only shallow regression-tree rules, and frozen held-out subgroup/complement evidence.
- Session-bootstrap intervals are displayed only where estimable.

## Project Control scoring under Master v0.4 §6.3

The original Phase 1 holdouts (seeds 811 and 912) were inspected under the provisional rubric. Root-level results files are historical. The scored v0.4 demo uses seeds 2026112801 and 2026112802 fixed before inspection. The original evidence, scorecard, hidden memberships and CSVs are archived in `evaluation_v04/`. Use the analyze commands above for a read-only demo. The offline replay entry point writes to a separate `evaluation_replay/` directory. Synthetic truth records the actual generator branches. The original generator uses a within-day streak for its positive injection, while the diagnostic uses the approved cross-day feature. The frozen evaluation recovered 0/2 injections and produced zero supported null rules.

Each evidence file records the parameters, partition dates and sizes, discovery sample SD (ddof=1), realized leaf minimum, ranked rules, per-group means and counts, interval seeds, valid resamples, and qualification failures. The existing coarse split grid and generator strengths are retained. Bootstrap percentiles use linear interpolation. Nominal 95% intervals are unadjusted for multiple comparisons and date resampling can leave cross-day dependence. Findings describe synthetic retrospective associations only. Holding duration is observed after close. No causal inference or trading advice.

The offline scorecard compares every audited rule to each true held-out subgroup. Recovery requires F1 ≥ 0.60, the intended direction in both partitions, and held-out support for the same rule. Each dataset has one fixed holdout. Phase 2 uses the scored v0.4 CSVs for both presets. Only validated analysis evidence enters the versioned reporting contract.
