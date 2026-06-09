#!/usr/bin/env python3
"""
futures.py — Download 5-min futures OHLCV for all configured symbols.

Usage:
    python futures.py

Stop anytime with Ctrl+C.  Restart to resume — completed contracts are skipped.

Output: data/futures/{SYMBOL}/{SYMBOL}_FUT_{EXPIRY}_5min.csv
Schema: timestamp, symbol, expiry, open, high, low, close, volume, open_interest

Note:  Each monthly expiry is treated as one checkpoint unit.
       A contract is fetched only for the period it was active
       within the configured date range.
"""
import time
from datetime import datetime, timedelta

import _progress as progress
from _auth import get_kite_client
from _config import DATE_FROM, DATE_TO, FUTURES_DIR, INTERVAL, SYMBOLS
from _fetcher import fetch_chunks
from _instruments import build_map
from _storage import save_df

SCRIPT = "futures"

# Approximate length of a futures contract (3 monthly cycles)
_CONTRACT_LIFE_DAYS = 90


def main() -> None:
    progress.init(SCRIPT)
    kite        = get_kite_client()
    instruments = build_map(kite)

    # Flatten to (symbol, expiry_str, token) tasks
    tasks: list[tuple[str, str, int]] = []
    for symbol in SYMBOLS:
        for fut in instruments.get(symbol, {}).get("futures", []):
            tasks.append((symbol, fut["expiry"], fut["token"]))

    if not tasks:
        print("[futures] No futures instruments found. Check instrument map.")
        return

    total      = len(tasks)
    done_count = sum(1 for sym, exp, _ in tasks if progress.is_done(f"{sym}_{exp}"))
    remaining  = total - done_count

    print(f"\n[futures] {done_count}/{total} contracts already done. {remaining} to fetch.\n")

    date_from_dt = datetime.strptime(DATE_FROM, "%Y-%m-%d")
    date_to_dt   = datetime.strptime(DATE_TO,   "%Y-%m-%d")
    start_ts     = time.time()
    fetched      = 0

    for i, (symbol, expiry_str, token) in enumerate(tasks, 1):
        key = f"{symbol}_{expiry_str}"

        if progress.is_done(key):
            print(f"  [{i:04d}/{total}]  {symbol:<15}  {expiry_str}  SKIP")
            continue

        expiry_dt  = datetime.strptime(expiry_str, "%Y-%m-%d")
        fetch_from = max(date_from_dt, expiry_dt - timedelta(days=_CONTRACT_LIFE_DAYS))
        fetch_to   = min(date_to_dt,  expiry_dt)

        print(
            f"  [{i:04d}/{total}]  {symbol:<15}  {expiry_str}  fetching ...",
            end="", flush=True,
        )

        df = fetch_chunks(
            kite, token,
            fetch_from.strftime("%Y-%m-%d"),
            fetch_to.strftime("%Y-%m-%d"),
            INTERVAL, oi=True,
        )

        if df.empty:
            print("  no data returned")
            progress.mark_done(key)
            continue

        df["symbol"] = symbol
        df["expiry"] = expiry_str

        cols = ["timestamp", "symbol", "expiry", "open", "high", "low", "close",
                "volume", "open_interest"]
        df   = df[[c for c in cols if c in df.columns]]

        out = FUTURES_DIR / symbol / f"{symbol}_FUT_{expiry_str}_5min.csv"
        save_df(out, df, dedup_cols=["timestamp", "symbol", "expiry"])
        progress.mark_done(key)
        fetched += 1

        elapsed = time.time() - start_ts
        rate    = fetched / elapsed if elapsed > 0 else 0
        eta_s   = (remaining - fetched) / rate if rate > 0 else 0
        print(f"  {len(df):>8,} rows  |  ETA {_fmt(eta_s)}")

    print(f"\n[futures] Done. {progress.count_done()}/{total} contracts complete.")


def _fmt(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s   = divmod(rem, 60)
    return f"{h}h {m:02d}m {s:02d}s" if h else f"{m}m {s:02d}s"


if __name__ == "__main__":
    main()
