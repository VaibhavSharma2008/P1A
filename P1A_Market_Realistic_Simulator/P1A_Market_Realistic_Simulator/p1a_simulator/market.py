"""Stylized one-minute intraday market-path simulator for P1A."""

from dataclasses import dataclass
import numpy as np
import json
from pathlib import Path
from functools import lru_cache


@dataclass(frozen=True)
class MarketPath:
    minute_returns: np.ndarray
    minute_volatility: np.ndarray
    regime: np.ndarray

    @property
    def session_return_pct(self):
        return float(np.expm1(np.sum(self.minute_returns)) * 100.0)

    @property
    def realized_volatility_pct(self):
        return float(np.sqrt(np.sum(self.minute_returns ** 2)) * 100.0)

@lru_cache(maxsize=1)
def load_market_calibration():
    path = (
        Path(__file__).resolve().parent.parent
        / "manifests"
        / "market_calibration.json"
    )

    if not path.exists():
        raise FileNotFoundError(
            "Run calibrate_market.py first. "
            "market_calibration.json is missing."
        )

    with path.open("r", encoding="utf-8") as f:
        config = json.load(f)

    required = [
        "minute_equivalent_sigma",
        "intraday_volatility_profile_5m",
        "stress_volatility_ratio",
        "student_t_degrees_freedom",
        "jump_threshold",
        "jump_frequency",
    ]

    missing = [key for key in required if key not in config]

    if missing:
        raise ValueError(f"Calibration fields missing: {missing}")

    return config
def simulate_market_path(rng: np.random.Generator, minutes: int = 375):
    if minutes < 2:
        raise ValueError("minutes must be at least 2")

    # Persistent calm/stressed volatility regimes.
    config = load_market_calibration()

    calibrated_sigma = float(config["minute_equivalent_sigma"])
    profile = np.asarray(
        config["intraday_volatility_profile_5m"],
        dtype=float
    )
    stress_ratio = float(config["stress_volatility_ratio"])
    df = float(config["student_t_degrees_freedom"])
    jump_threshold = float(config["jump_threshold"])
    jump_frequency = float(config["jump_frequency"])

    if len(profile) != 75 or calibrated_sigma <= 0:
        raise ValueError("Invalid market calibration parameters")

    # Persistent calm/stressed regimes.
    regimes = np.zeros(minutes, dtype=np.int8)
    state = 0

    for i in range(minutes):
        if i and rng.random() < (0.008 if state == 0 else 0.035):
            state = 1 - state
        regimes[i] = state

    regime_multiplier = np.where(
        regimes == 0,
        0.78,
        np.clip(stress_ratio, 1.15, 3.0)
    )

    minute = np.arange(minutes)
    bucket = np.minimum(minute // 5, 74)
    seasonal = profile[bucket]

    variance = np.empty(minutes, dtype=float)
    returns = np.empty(minutes, dtype=float)
    sigma_out = np.empty(minutes, dtype=float)

    base_sigma = calibrated_sigma * regime_multiplier
    variance[0] = base_sigma[0] ** 2

    df = float(np.clip(df, 4.5, 30.0))
    t_scale = np.sqrt((df - 2.0) / df)

    for i in range(minutes):
        if i:
            long_run = (
    calibrated_sigma * seasonal[i] * regime_multiplier[i]
) ** 2

            # GARCH-like volatility clustering.
            variance[i] = (
                0.06 * long_run
                + 0.10 * returns[i - 1] ** 2
                + 0.84 * variance[i - 1]
            )

            variance[i] = max(
                variance[i],
                (calibrated_sigma * 0.35) ** 2
            )

        sigma = (
    np.sqrt(variance[i])
    * seasonal[i]
    * regime_multiplier[i]
)
        sigma_out[i] = sigma

        innovation = rng.standard_t(df) * t_scale

        # Rare market jump shocks.
        jump = (
    rng.exponential(max(jump_threshold, 1e-6))
    * rng.choice([-1.0, 1.0])
    if rng.random() < jump_frequency
    else 0.0
)

        # Preserve a meaningful jump threshold from calibration.
        if abs(innovation) < jump_threshold:
            innovation *= t_scale

        returns[i] = sigma * innovation + jump

    return MarketPath(
        minute_returns=returns,
        minute_volatility=sigma_out,
        regime=regimes
    )