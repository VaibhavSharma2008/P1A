# P1A · Historical Trading Behaviour Diagnostics

[Open the Midnight Berry demo](https://p1a-codeverse.streamlit.app/) · [Submission checklist and walkthrough](SUBMISSION.md) · [Published source branch](https://github.com/VaibhavSharma2008/P1A/tree/integration/berry-release)

P1A examines synthetic closed intraday trades to find combinations of behaviours associated with historical net returns after fees. The dashboard shows which discovery rules remain supported on later trading dates. Its scope excludes forecasting, order execution, broker integration and live monitoring.

![Motion Studio displaying the injected fixture](screenshots/motion-studio/03-completed-results.png)

[Discover](screenshots/motion-studio/05-discover.png) · [Validate](screenshots/motion-studio/06-validate.png) · [Explain](screenshots/motion-studio/07-explain.png) · [Mobile dashboard](screenshots/motion-studio/10-mobile-results.png)

## Frozen demonstration results

| Synthetic fixture | Discovery trades / sessions | Held-out trades / sessions | Eligible / audited / supported rules | Demonstration outcome |
|---|---:|---:|---:|---|
| Injected | 816 / 49 | 356 / 21 | 7 / 3 / 1 | Recovery failed, 0 of 2 injected associations recovered |
| Return-null | 827 / 49 | 342 / 21 | 6 / 3 / 0 | Null demonstration passed, no sufficiently supported pattern |

Held-out support evaluates a discovered rule against the frozen statistical gates. Injection recovery also requires agreement with the generator's true subgroup and direction. [Archived scorecard](evaluation_v04/offline/scorecard.json)

## How a run works

1. **Validate and derive features.** The selected preset or synthetic upload enters [the loader](p1a/features.py). One row represents a fully closed intraday position. The required columns are `trade_id`, `entry_time`, `exit_time`, `position_value_inr`, `gross_pnl_inr` and `fees_inr`.
2. **Discover and audit.** A [shallow regression tree](p1a/analysis.py) discovers multi-feature rules on the earlier IST dates. The [rubric](p1a/rubric.py) evaluates the frozen rules on later dates using matching versus complementary trades.
3. **Explore evidence.** The [Streamlit dashboard](dashboard.py) consumes [validated analysis results](p1a/interface.py). Six charts cover realized P&L, session partition and trade counts, return differences, session-bootstrap intervals, observed behaviour combinations and partition-specific return distributions.
4. **Generate a report.** The [report engine](p1a/report.py) renders canonical facts and disclosures. Its optional Gemini adapter accepts verified evidence references. The submission walkthrough uses the deterministic report and requires no API key.

## Start the local dashboard

From the repository root in PowerShell, use Python 3.12 and the project virtual environment.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m streamlit run dashboard.py --server.address 127.0.0.1
```

Select a scored synthetic fixture or upload a standardized six-column CSV. Select **Enter the studio** to audit the frozen rules, choose a rule to inspect its partition comparisons, then select **Generate report**. Input changes clear prior findings and reports. Each analysis receives a fresh run ID. File processing and bootstrap calculations run in the Streamlit server process. Use synthetic uploads only.

The Motion Studio interface always generates the offline report from validated facts for the active run. Its browser component keeps chart ranges, rule selection, crosshairs and chapter navigation local. Python handles explicit analysis, dataset changes and report actions. The optional Gemini transport remains available for separately authorized private testing.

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

## Hosted preview

For a separate Motion Studio preview, select branch `integration/motion-studio-v5` and entrypoint `dashboard.py`. The verified local release environment uses Python 3.12 and the root `requirements.txt`. Leave Secrets empty for the offline demo. The Codespaces configuration also selects Python 3.12 and installs the root requirements.
