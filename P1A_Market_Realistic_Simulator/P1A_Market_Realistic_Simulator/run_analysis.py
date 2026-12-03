
"""P1A final chronological interaction discovery and holdout analysis."""

import json
from pathlib import Path
from itertools import combinations

import numpy as np
from p1a_simulator.pipeline import load_and_engineer

ROOT = Path(__file__).resolve().parent
INPUT = ROOT / "data" / "input"
OUTPUT = ROOT / "data" / "output"

FEATURES = [
    "entry_minute_of_day",
    "prior_entries_60m",
    "position_value_inr",
    "prior_completed_loss_streak",
    "holding_minutes",
]
TARGET = "net_return_pct"


def make_design(train, test):
    mean = train.mean(axis=0)
    scale = train.std(axis=0)
    scale[scale < 1e-10] = 1.0

    a = (train - mean) / scale
    b = (test - mean) / scale

    xa = [np.ones(len(a))]
    xb = [np.ones(len(b))]
    names = ["intercept"]

    for j, name in enumerate(FEATURES):
        xa.append(a[:, j])
        xb.append(b[:, j])
        names.append(name)

    for i, j in combinations(range(len(FEATURES)), 2):
        xa.append(a[:, i] * a[:, j])
        xb.append(b[:, i] * b[:, j])
        names.append(f"{FEATURES[i]} x {FEATURES[j]}")

    return np.column_stack(xa), np.column_stack(xb), names


def r2_score(actual, predicted):
    denominator = np.sum((actual - actual.mean()) ** 2)
    if denominator <= 1e-12:
        return float("nan")
    return float(
        1 - np.sum((actual - predicted) ** 2) / denominator
    )


def analyse(filename):
    table, quality = load_and_engineer(INPUT / filename)

    if not table:
        raise RuntimeError(f"No rows found in {filename}")

    dates = sorted({row["session_date"] for row in table})

    if len(dates) < 10:
        raise RuntimeError("At least 10 sessions are required")

    # Chronological split: first 70% discovery, final 30% holdout.
    split = int(len(dates) * 0.70)
    discovery_dates = set(dates[:split])

    train_rows = [
        row for row in table
        if row["session_date"] in discovery_dates
    ]
    test_rows = [
        row for row in table
        if row["session_date"] not in discovery_dates
    ]

    def matrix(rows):
        return np.asarray([
            [float(row[f]) for f in FEATURES]
            for row in rows
        ], dtype=float)

    y_train = np.asarray(
        [float(row[TARGET]) for row in train_rows]
    )
    y_test = np.asarray(
        [float(row[TARGET]) for row in test_rows]
    )

    x_train, x_test, names = make_design(
        matrix(train_rows),
        matrix(test_rows)
    )

    # Ridge stabilization; no penalty on intercept.
    penalty = np.eye(x_train.shape[1]) * 0.75
    penalty[0, 0] = 0.0

    beta = np.linalg.solve(
        x_train.T @ x_train + penalty,
        x_train.T @ y_train
    )

    train_prediction = x_train @ beta
    test_prediction = x_test @ beta

    interactions = [
        {
            "name": name,
            "coefficient": float(coef)
        }
        for name, coef in zip(names[6:], beta[6:])
    ]

    interactions.sort(
        key=lambda item: abs(item["coefficient"]),
        reverse=True
    )

    residual = y_test - test_prediction

    result = {
        "dataset": filename,
        "trades": len(table),
        "sessions": len(dates),
        "discovery_sessions": split,
        "holdout_sessions": len(dates) - split,
        "discovery_r2": r2_score(
            y_train, train_prediction
        ),
        "holdout_r2": r2_score(
            y_test, test_prediction
        ),
        "holdout_mae": float(
            np.mean(np.abs(residual))
        ),
        "top_discovery_interactions": interactions[:10],
        "quality_report": repr(quality),
    }

    return result


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)

    results = {}

    for label, filename in [
        ("injected", "injected_patterns.csv"),
        ("null", "null_patterns.csv"),
    ]:
        result = analyse(filename)
        results[label] = result

        print(f"\n===== {label.upper()} DATASET =====")
        print("Trades:", result["trades"])
        print("Sessions:", result["sessions"])
        print("Discovery sessions:", result["discovery_sessions"])
        print("Holdout sessions:", result["holdout_sessions"])
        print(f"Discovery R2: {result['discovery_r2']:.4f}")
        print(f"Holdout R2: {result['holdout_r2']:.4f}")
        print(f"Holdout MAE: {result['holdout_mae']:.4f}")

        print("\nStrongest discovery interactions:")
        for item in result["top_discovery_interactions"][:5]:
            print(
                f"  {item['name']}: "
                f"{item['coefficient']:+.4f}"
            )

    report = {
        "target": TARGET,
        "predictors": FEATURES,
        "method": (
            "Chronological 70/30 session split; "
            "ridge-stabilized linear model with all "
            "pairwise feature interactions."
        ),
        "results": results,
        "limitations": [
            "Associational, not causal.",
            "Holding duration is only known after trade closure.",
            "Synthetic recovery does not prove live-market generalization.",
            "The null is a false-discovery comparison, not a guarantee "
            "that every sample correlation is zero."
        ]
    }

    report_path = OUTPUT / "final_analysis_report.json"
    report_path.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8"
    )

    print("\nReport saved:", report_path)
    print("\nANALYSIS COMPLETE")


if __name__ == "__main__":
    main()
