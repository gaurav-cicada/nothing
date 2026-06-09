#!/usr/bin/env python3
"""
equity.py — Download 5-min equity OHLCV for all configured symbols.

Usage:
    python equity.py

Stop anytime with Ctrl+C.  Restart to resume — completed symbols are skipped.

Output: data/equity/{SYMBOL}/{SYMBOL}_equity_5min.csv
Schema: timestamp, symbol, open, high, low, close, volume
"""
import time
from datetime import datetime

import _progress as progress
from _auth import get_kite_client
from _config import DATE_FROM, DATE_TO, EQUITY_DIR, INTERVAL, SYMBOLS
from _fetcher import fetch_chunks
from _instruments import build_map
from _storage import save_df

SCRIPT = "equity"


def main() -> None:
    progress.init(SCRIPT)
    kite        = get_kite_client()
    instruments = build_map(kite)

    total      = len(SYMBOLS)
    done_count = sum(1 for s in SYMBOLS if progress.is_done(s))
    remaining  = total - done_count

    print(f"\n[equity] {done_count}/{total} symbols already done. {remaining} to fetch.\n")

    start_ts = time.time()
    fetched  = 0

    for i, symbol in enumerate(SYMBOLS, 1):
        if progress.is_done(symbol):
            print(f"  [{i:02d}/{total}]  {symbol:<15}  SKIP")
            continue

        token = instruments.get(symbol, {}).get("equity_token")
        if token is None:
            print(f"  [{i:02d}/{total}]  {symbol:<15}  WARN  no equity token found")
            progress.mark_done(symbol)
            continue

        print(f"  [{i:02d}/{total}]  {symbol:<15}  fetching ...", end="", flush=True)

        df = fetch_chunks(kite, token, DATE_FROM, DATE_TO, INTERVAL, oi=False)

        if df.empty:
            print("  no data returned")
            progress.mark_done(symbol)
            continue

        df["symbol"] = symbol
        # Reorder columns to match schema
        cols = ["timestamp", "symbol", "open", "high", "low", "close", "volume"]
        df   = df[[c for c in cols if c in df.columns]]

        out = EQUITY_DIR / symbol / f"{symbol}_equity_5min.csv"
        save_df(out, df, dedup_cols=["timestamp", "symbol"])
        progress.mark_done(symbol)
        fetched += 1

        # ETA estimate
        elapsed = time.time() - start_ts
        rate    = fetched / elapsed if elapsed > 0 else 0
        eta_s   = (remaining - fetched) / rate if rate > 0 else 0
        eta_str = _fmt_duration(eta_s)

        print(f"  {len(df):>8,} rows  |  ETA {eta_str}")

    print(f"\n[equity] Done. {progress.count_done()}/{total} symbols complete.")


def _fmt_duration(seconds: float) -> str:
    seconds = int(seconds)
    h, rem  = divmod(seconds, 3600)
    m, s    = divmod(rem, 60)
    return f"{h}h {m:02d}m {s:02d}s" if h else f"{m}m {s:02d}s"


if __name__ == "__main__":
    main()
