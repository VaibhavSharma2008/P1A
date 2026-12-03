"""
P1A paired synthetic trade-history generator.

Produces:
1. injected_patterns.csv
2. null_patterns.csv

Both datasets share the same:
- Entry schedule
- Holding durations
- Position values
- Directions
- Fees
- Market-session paths

Only the outcome-generation process differs.
"""

import csv
import json
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import numpy as np

from .constants import RAW_COLUMNS, IST
from .market import simulate_market_path


def money(value):
    return Decimal(str(value)).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP
    )


def sigmoid(x):
    if x >= 0:
        z = np.exp(-x)
        return float(1.0 / (1.0 + z))

    z = np.exp(x)
    return float(z / (1.0 + z))


def weekday_sessions(count):
    days = []
    day = datetime(2026, 1, 5, 9, 15, tzinfo=IST)

    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)

        day += timedelta(days=1)

    return days


def build_blueprint(seed, sessions, trade_range):
    """
    Create identical activity and market context for both conditions.
    """

    rng = np.random.default_rng(seed)
    days = weekday_sessions(sessions)

    schedule = []

    # 09:16 to 15:26 entry window.
    minutes = np.arange(1, 372)

    # Opening and closing activity peaks.
    weights = (
        0.40
        + 0.90 * np.exp(-((minutes - 28.0) / 43.0) ** 2)
        + 0.78 * np.exp(-((minutes - 337.0) / 48.0) ** 2)
    )

    weights = weights / weights.sum()

    for session_index, day in enumerate(days):

        trade_count = int(
            rng.integers(trade_range[0], trade_range[1] + 1)
        )

        chosen = rng.choice(
            minutes,
            size=trade_count,
            replace=True,
            p=weights
        )

        for minute in chosen:

            entry = day + timedelta(minutes=int(minute))

            # Right-skewed holding duration.
            holding = int(
                np.clip(
                    rng.lognormal(mean=2.68, sigma=0.62),
                    1,
                    150
                )
            )

            entry_minute = int(minute)

            exit_minute = min(
                375,
                entry_minute + max(1, holding)
            )

            if exit_minute <= entry_minute:
                exit_minute = entry_minute + 1

            exit_time = day + timedelta(minutes=exit_minute)

            # Log-uniform position values between ₹5,000 and ₹1,00,000.
            position = money(
                np.exp(
                    rng.uniform(
                        np.log(5000.0),
                        np.log(100000.0)
                    )
                )
            )

            # Synthetic all-in round-trip fee assumption.
            fee_rate = rng.uniform(0.00045, 0.00105)

            fee = money(
                max(2.0, float(position) * fee_rate)
            )

            direction = -1 if rng.random() < 0.48 else 1

            schedule.append({
                "entry_time": entry,
                "exit_time": exit_time,
                "position_value_inr": position,
                "fees_inr": fee,
                "direction": direction,
                "entry_minute": entry_minute,
                "session_index": session_index,
                "session_date": day.date(),
                "holding_minutes": (
                    exit_time - entry
                ).total_seconds() / 60.0
            })

    schedule.sort(
        key=lambda row: row["entry_time"]
    )

    # Shared exogenous market paths.
    market_rng = np.random.default_rng(seed + 7919)

    markets = {
        day.date(): simulate_market_path(market_rng)
        for day in days
    }

    return schedule, markets


def generate_condition(schedule, markets, outcome_seed, condition):

    rng = np.random.default_rng(outcome_seed)

    rows = []
    by_entry = defaultdict(list)
    exits = defaultdict(list)

    for index, source in enumerate(schedule):

        row = dict(source)

        row["trade_id"] = f"T{index + 1:07d}"
        row["_net"] = None
        row["_gross"] = None

        rows.append(row)

        by_entry[row["entry_time"]].append(row)
        exits[row["exit_time"]].append(row)

    exit_times = sorted(exits)

    exit_index = 0
    completed_loss_streak = 0

    entry_history = defaultdict(list)

    for entry_time in sorted(by_entry):

        # Only exits strictly earlier than the current entry are available.
        while (
            exit_index < len(exit_times)
            and exit_times[exit_index] < entry_time
        ):

            batch_time = exit_times[exit_index]
            batch = exits[batch_time]

            batch_net = [
                row["_net"]
                for row in batch
            ]

            # Simultaneous exits are processed atomically.
            if all(value < 0 for value in batch_net):
                completed_loss_streak += len(batch_net)
            else:
                completed_loss_streak = 0

            exit_index += 1

        history = entry_history[entry_time.date()]

        cutoff = entry_time - timedelta(minutes=60)

        prior_frequency = sum(
            cutoff <= previous < entry_time
            for previous in history
        )

        market = markets[entry_time.date()]

        market_return_pct = market.session_return_pct
        market_rv_pct = market.realized_volatility_pct

        # Shared global market baseline.
        base_scale = float(
            np.clip(
                0.42 + 0.20 * market_rv_pct,
                0.55,
                1.10
            )
        )

        # Simultaneous entries receive identical historical state.
        for row in by_entry[entry_time]:

            base_noise = float(
                rng.standard_t(6)
                * np.sqrt(4.0 / 6.0)
                * base_scale
            )

            market_component = (
                0.16
                * market_return_pct
                * row["direction"]
            )

            baseline_return = market_component + base_noise

            if condition == "injected":

                # Pattern 1:
                # Late-session entry x high recent trading frequency.

                late_session = sigmoid(
                    (row["entry_minute"] - 318.0) / 27.0
                )

                elevated_frequency = sigmoid(
                    (prior_frequency - 2.6) / 1.15
                )

                effect_one = (
                    -0.58
                    * late_session
                    * elevated_frequency
                )

                # Pattern 2:
                # Previous completed losses x longer holding duration.

                loss_state = np.clip(
                    completed_loss_streak / 4.0,
                    0.0,
                    1.0
                )

                long_holding = np.clip(
                    (row["holding_minutes"] - 8.0) / 45.0,
                    0.0,
                    1.0
                )

                effect_two = (
                    -0.82
                    * loss_state
                    * long_holding
                )

                intended_return = (
                    baseline_return
                    + effect_one
                    + effect_two
                )

            else:

                # Null: no intentional behavioural return effects.
                intended_return = baseline_return

            net_pnl = money(
                float(row["position_value_inr"])
                * intended_return
                / 100.0
            )

            gross_pnl = money(
                net_pnl + row["fees_inr"]
            )

            row["_net"] = net_pnl
            row["_gross"] = gross_pnl

        # Record entries only after all simultaneous entries are processed.
        history.extend(
            [entry_time] * len(by_entry[entry_time])
        )

    return rows


def generate_datasets(
    output_dir="data/input",
    manifest_dir="manifests",
    seed=20261128,
    sessions=80,
    trades_per_session=(12, 19)
):

    if sessions < 2:
        raise ValueError("sessions must be at least 2")

    if (
        len(trades_per_session) != 2
        or trades_per_session[0] < 1
        or trades_per_session[1] < trades_per_session[0]
    ):
        raise ValueError(
            "Invalid trades_per_session range"
        )

    output = Path(output_dir)
    manifest = Path(manifest_dir)

    output.mkdir(parents=True, exist_ok=True)
    manifest.mkdir(parents=True, exist_ok=True)

    schedule, markets = build_blueprint(
        seed,
        sessions,
        tuple(trades_per_session)
    )

    injected = generate_condition(
        schedule,
        markets,
        seed + 104729,
        "injected"
    )

    null = generate_condition(
        schedule,
        markets,
        seed + 130363,
        "null"
    )

    datasets = {
        "injected_patterns.csv": injected,
        "null_patterns.csv": null
    }

    for filename, rows in datasets.items():

        with (output / filename).open(
            "w",
            encoding="utf-8",
            newline=""
        ) as file:

            writer = csv.DictWriter(
                file,
                fieldnames=RAW_COLUMNS
            )

            writer.writeheader()

            for row in rows:

                writer.writerow({
                    "trade_id": row["trade_id"],

                    "entry_time": row["entry_time"].isoformat(
                        timespec="seconds"
                    ),

                    "exit_time": row["exit_time"].isoformat(
                        timespec="seconds"
                    ),

                    "position_value_inr": format(
                        row["position_value_inr"],
                        ".2f"
                    ),

                    "gross_pnl_inr": format(
                        row["_gross"],
                        ".2f"
                    ),

                    "fees_inr": format(
                        row["fees_inr"],
                        ".2f"
                    )
                })

    # Offline truth only. Never pass this file to ML or discovery.
    truth = {
        "manifest_type": (
            "offline_generator_truth_do_not_expose_to_analysis"
        ),

        "generator_version": "2.0.0",

        "base_seed": seed,
        "market_seed": seed + 7919,
        "injected_outcome_seed": seed + 104729,
        "null_outcome_seed": seed + 130363,

        "sessions": sessions,

        "trades_per_session_range": list(
            trades_per_session
        ),

        "paired_design": (
            "Identical schedule, holding durations, "
            "directions, position values, fees and "
            "market-session paths."
        ),

        "market_model": [
            "Persistent calm and stressed volatility regimes",
            "GARCH-like volatility clustering",
            "U-shaped intraday volatility",
            "Standardized Student-t innovations",
            "Rare jump shocks"
        ],

        "injected_patterns": [
            {
                "name": "late_entry_x_recent_frequency",
                "direction": (
                    "Higher prior-hour entry frequency "
                    "combined with later entry is associated "
                    "with lower net_return_pct."
                ),
                "effect": "-0.82 percentage points at maximum interaction strength"
            },
            {
                "name": "prior_loss_streak_x_holding_duration",
                "direction": (
                    "At least two prior completed losses "
                    "combined with longer holding is associated "
                    "with lower net_return_pct."
                ),
                "effect": "-0.82 percentage points at maximum interaction strength",
                "availability": (
                    "Holding duration is retrospective and "
                    "known only after the trade closes."
                )
            }
        ],

        "null_condition": (
            "Net percentage returns use a shared session-level "
            "market baseline plus independent heavy-tailed noise. "
            "No intentional behavioural return effects."
        ),

        "fee_assumption": (
            "Synthetic all-in round-trip fee between "
            "0.045% and 0.105% of position value, "
            "with a ₹2 minimum. Not a broker tariff claim."
        ),

        "warning": (
            "Stylized synthetic intraday market process. "
            "Not calibrated to actual NSE order-book or "
            "broker execution data. Keep this manifest "
            "outside discovery and evaluation inputs."
        )
    }

    (manifest / "synthetic_truth.json").write_text(
        json.dumps(truth, indent=2),
        encoding="utf-8"
    )

    return {
        "injected_path": str(
            output / "injected_patterns.csv"
        ),

        "null_path": str(
            output / "null_patterns.csv"
        ),

        "injected_rows": len(injected),
        "null_rows": len(null),

        "manifest_path": str(
            manifest / "synthetic_truth.json"
        )
    }