
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parent
RAW_DIR = ROOT / "data" / "market_raw"
OUTPUT = ROOT / "manifests" / "market_calibration.json"

TICKERS = [
    "^NSEI",
    "RELIANCE.NS",
    "HDFCBANK.NS",
    "ICICIBANK.NS",
    "INFY.NS",
    "SBIN.NS",
]

INTERVAL = "5m"
PERIOD = "60d"


def download_one(ticker):
    print(f"Downloading {ticker} ...")

    data = yf.download(
        ticker,
        period=PERIOD,
        interval=INTERVAL,
        auto_adjust=True,
        prepost=False,
        progress=False,
        threads=False,
        multi_level_index=False,
        timeout=25,
    )

    if data is None or data.empty:
        print(f"WARNING: No data returned for {ticker}")
        return None

    data = data.dropna(subset=["Open", "High", "Low", "Close"])
    data = data[~data.index.duplicated(keep="first")]

    if data.empty:
        print(f"WARNING: No valid candles for {ticker}")
        return None

    data.index.name = "timestamp"
    data.to_csv(RAW_DIR / f"{ticker.replace('^', '')}.csv")

    print(
        f"  {len(data)} candles | "
        f"{data.index.min()} -> {data.index.max()}"
    )

    return data


def main():
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    downloaded = {}
    for ticker in TICKERS:
        try:
            data = download_one(ticker)
            if data is not None:
                downloaded[ticker] = data
        except Exception as exc:
            print(f"ERROR downloading {ticker}: {exc}")

        time.sleep(1)

    if "^NSEI" not in downloaded:
        raise RuntimeError(
            "NIFTY 50 data unavailable. "
            "Check internet connection and Yahoo ticker access."
        )

    index_data = downloaded["^NSEI"].copy()

    close = index_data["Close"].astype(float)
    log_returns = np.log(close / close.shift(1)).dropna()

    # Five-minute returns are converted to a one-minute
    # volatility-equivalent scale for the simulator.
    minute_equivalent = log_returns / np.sqrt(5.0)

    abs_returns = minute_equivalent.abs()

    # Intraday volatility profile: 75 five-minute buckets.
    intraday = pd.DataFrame({
        "return": minute_equivalent.to_numpy(),
        "minute": (
            minute_equivalent.index.hour * 60
            + minute_equivalent.index.minute
        ),
    })

    intraday = intraday[
        (intraday["minute"] >= 9 * 60 + 15)
        & (intraday["minute"] < 15 * 60 + 30)
    ]

    intraday["bucket"] = (
        (intraday["minute"] - (9 * 60 + 15)) // 5
    ).astype(int)

    profile = (
        intraday.groupby("bucket")["return"]
        .apply(lambda x: float(np.sqrt(np.mean(x ** 2))))
    )

    profile = profile.reindex(range(75)).interpolate(
        limit_direction="both"
    )

    profile_values = profile.to_numpy(dtype=float)

    overall_sigma = float(
        np.sqrt(np.mean(minute_equivalent ** 2))
    )

    # Robust empirical tail and stress statistics.
    q995 = float(abs_returns.quantile(0.995))
    q90 = float(abs_returns.quantile(0.90))
    q50 = float(abs_returns.quantile(0.50))

    # Rolling realized volatility over one trading hour.
    rolling_vol = minute_equivalent.rolling(12).std().dropna()

    stress_ratio = (
        float(rolling_vol.quantile(0.90) /
              max(rolling_vol.quantile(0.50), 1e-12))
        if len(rolling_vol) else 2.0
    )

    # Student-t degrees of freedom approximation from empirical
    # excess kurtosis. Keep within a numerically stable range.
    excess_kurtosis = float(minute_equivalent.kurtosis())

    if excess_kurtosis > 0.1:
        degrees_freedom = float(
            np.clip(6.0 / excess_kurtosis + 4.0, 4.5, 30.0)
        )
    else:
        degrees_freedom = 30.0

    # Empirical jump threshold and frequency.
    jump_threshold = max(q995, 1e-6)
    jump_frequency = float(
        (abs_returns > jump_threshold).mean()
    )

    # Normalize the observed intraday profile.
    profile_mean = float(np.mean(profile_values))
    if profile_mean <= 0:
        raise RuntimeError("Invalid intraday volatility profile")

    normalized_profile = (
        profile_values / profile_mean
    ).tolist()

    result = {
        "source": "Yahoo Finance via yfinance",
        "calibration_ticker": "^NSEI",
        "cross_section_tickers": list(downloaded.keys()),
        "interval": INTERVAL,
        "period": PERIOD,
        "auto_adjust": True,
        "bars": int(len(index_data)),
        "start": str(index_data.index.min()),
        "end": str(index_data.index.max()),
        "timezone": str(index_data.index.tz),
        "minutes_per_bar": 5,
        "minute_equivalent_sigma": overall_sigma,
        "intraday_volatility_profile_5m": normalized_profile,
        "stress_volatility_ratio": stress_ratio,
        "student_t_degrees_freedom": degrees_freedom,
        "absolute_return_q90": q90,
        "absolute_return_q995": q995,
        "jump_threshold": jump_threshold,
        "jump_frequency": jump_frequency,
        "excess_kurtosis": excess_kurtosis,
        "method": (
            "Empirical five-minute NIFTY returns; "
            "volatility-equivalent minute scaling; "
            "intraday RMS profile; rolling-volatility stress "
            "ratio; tail-based jump diagnostics."
        ),
        "warning": (
            "Yahoo Finance data is a third-party historical source. "
            "Five-minute bars do not reproduce order-book microstructure, "
            "bid-ask spreads, market impact or broker execution."
        ),
    }

    OUTPUT.write_text(
        json.dumps(result, indent=2),
        encoding="utf-8"
    )

    print("\nCALIBRATION COMPLETE")
    print("Successful tickers:", len(downloaded))
    print("NIFTY candles:", len(index_data))
    print("Minute-equivalent volatility:", overall_sigma)
    print("Stress ratio:", stress_ratio)
    print("Student-t df:", degrees_freedom)
    print("Calibration saved:", OUTPUT)


if __name__ == "__main__":
    main()
