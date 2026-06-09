#!/usr/bin/env python3
"""
options.py — Download 5-min options OHLCV for all configured symbols.

Usage:
    python options.py

Stop anytime with Ctrl+C.  Restart to resume — completed expiries are skipped.

Output: data/options/{SYMBOL}/{SYMBOL}_options_{EXPIRY}_5min.csv
Schema: timestamp, symbol, expiry, strike, option_type,
        open, high, low, close, volume, open_interest,
        implied_volatility, delta, gamma, theta, vega, rho

Note: Greek columns are NaN placeholder until greeks.py is run.
      OTM_STRIKE_RANGE in _config.py controls how many strikes are fetched
      (default ATM ± 5, covering the most liquid strikes).

      Options data is limited to contracts currently visible in the Kite
      instruments API (typically active + last ~2 months of expired contracts).
      Run this script regularly to build up a continuous historical record.
"""
import time
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

import _progress as progress
from _auth import get_kite_client
from _config import DATE_FROM, DATE_TO, INTERVAL, OPTIONS_DIR, SYMBOLS
from _fetcher import fetch_chunks
from _instruments import build_map
from _storage import save_df

SCRIPT = "options"

_CONTRACT_LIFE_DAYS = 90
_GREEK_COLS = [
    "implied_volatility", "delta", "gamma", "theta", "vega", "rho",
]


def main() -> None:
    progress.init(SCRIPT)
    kite        = get_kite_client()
    instruments = build_map(kite)

    # Build (symbol, expiry) task list
    tasks: list[tuple[str, str]] = []
    for symbol in SYMBOLS:
        for expiry_str in instruments.get(symbol, {}).get("options", {}):
            tasks.append((symbol, expiry_str))

    if not tasks:
        print(
            "[options] No option instruments found.\n"
            "          This usually means all contracts in your date range have expired\n"
            "          and are no longer in the Kite instruments list.\n"
            "          Run this script again in future to capture new expiries."
        )
        return

    total      = len(tasks)
    done_count = sum(1 for sym, exp in tasks if progress.is_done(f"{sym}_{exp}"))
    remaining  = total - done_count

    print(f"\n[options] {done_count}/{total} expiry tasks already done. {remaining} to fetch.\n")

    date_from_dt = datetime.strptime(DATE_FROM, "%Y-%m-%d")
    date_to_dt   = datetime.strptime(DATE_TO,   "%Y-%m-%d")
    start_ts     = time.time()
    fetched      = 0

    for i, (symbol, expiry_str) in enumerate(tasks, 1):
        key = f"{symbol}_{expiry_str}"

        if progress.is_done(key):
            print(f"  [{i:04d}/{total}]  {symbol:<15}  {expiry_str}  SKIP")
            continue

        expiry_dt  = datetime.strptime(expiry_str, "%Y-%m-%d")
        fetch_from = max(date_from_dt, expiry_dt - timedelta(days=_CONTRACT_LIFE_DAYS))
        fetch_to   = min(date_to_dt,  expiry_dt)

        strikes_dict: dict = instruments[symbol]["options"].get(expiry_str, {})
        n_instruments = sum(len(v) for v in strikes_dict.values())  # CE+PE per strike

        print(
            f"  [{i:04d}/{total}]  {symbol:<15}  {expiry_str}  "
            f"{len(strikes_dict)} strikes × 2 = {n_instruments} series ...",
            flush=True,
        )

        frames: list[pd.DataFrame] = []

        for strike, option_types in strikes_dict.items():
            for opt_type, token in option_types.items():
                df = fetch_chunks(
                    kite, token,
                    fetch_from.strftime("%Y-%m-%d"),
                    fetch_to.strftime("%Y-%m-%d"),
                    INTERVAL, oi=True,
                )
                if df.empty:
                    continue

                df["symbol"]      = symbol
                df["expiry"]      = expiry_str
                df["strike"]      = float(strike)
                df["option_type"] = opt_type
                for col in _GREEK_COLS:
                    df[col] = np.nan

                frames.append(df)

        if not frames:
            print(f"          → no data returned for any series")
            progress.mark_done(key)
            continue

        full_df = pd.concat(frames, ignore_index=True)

        # Enforce schema column order
        cols = [
            "timestamp", "symbol", "expiry", "strike", "option_type",
            "open", "high", "low", "close", "volume", "open_interest",
        ] + _GREEK_COLS
        full_df = full_df[[c for c in cols if c in full_df.columns]]

        out = OPTIONS_DIR / symbol / f"{symbol}_options_{expiry_str}_5min.csv"
        save_df(
            out, full_df,
            dedup_cols=["timestamp", "symbol", "expiry", "strike", "option_type"],
        )
        progress.mark_done(key)
        fetched += 1

        elapsed = time.time() - start_ts
        rate    = fetched / elapsed if elapsed > 0 else 0
        eta_s   = (remaining - fetched) / rate if rate > 0 else 0
        print(f"          → {len(full_df):>8,} rows saved  |  ETA {_fmt(eta_s)}")

    print(
        f"\n[options] Done. {progress.count_done()}/{total} expiry tasks complete.\n"
        f"[options] Run greeks.py next to compute IV and Greeks."
    )


def _fmt(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s   = divmod(rem, 60)
    return f"{h}h {m:02d}m {s:02d}s" if h else f"{m}m {s:02d}s"


if __name__ == "__main__":
    main()
