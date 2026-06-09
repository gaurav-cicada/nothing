#!/usr/bin/env python3
"""
indicators.py — Compute PCR (Put/Call Ratio) and Max Pain from options data.

Usage:
    python indicators.py

No API calls.  Run after options.py (greeks.py is not required first).
Stop anytime with Ctrl+C; restart to resume.

Output:
    data/market/pcr/{SYMBOL}_pcr_daily.csv
        date, symbol, expiry, put_oi, call_oi, pcr

    data/market/max_pain/{SYMBOL}_max_pain_daily.csv
        date, symbol, expiry, max_pain_strike
"""
import time
from pathlib import Path

import numpy as np
import pandas as pd

import _progress as progress
from _config import MARKET_DIR, OPTIONS_DIR, SYMBOLS

SCRIPT = "indicators"

PCR_DIR      = MARKET_DIR / "pcr"
MAX_PAIN_DIR = MARKET_DIR / "max_pain"


# ── Indicator maths ───────────────────────────────────────────────────────────

def _pcr(day_df: pd.DataFrame) -> dict:
    put_oi  = day_df.loc[day_df["option_type"] == "PE", "open_interest"].sum()
    call_oi = day_df.loc[day_df["option_type"] == "CE", "open_interest"].sum()
    pcr     = put_oi / call_oi if call_oi > 0 else np.nan
    return {"put_oi": put_oi, "call_oi": call_oi, "pcr": pcr}


def _max_pain(day_df: pd.DataFrame) -> float:
    """
    Max Pain = strike at which total monetary pain to option buyers is minimised.
    pain(K) = Σ CE_OI × max(0, K − strike)  +  Σ PE_OI × max(0, strike − K)
    """
    strikes = sorted(day_df["strike"].unique())
    if len(strikes) < 2:
        return np.nan

    ce_df = day_df[day_df["option_type"] == "CE"].copy()
    pe_df = day_df[day_df["option_type"] == "PE"].copy()

    # Pre-index for speed
    ce_oi = ce_df.set_index("strike")["open_interest"]
    pe_oi = pe_df.set_index("strike")["open_interest"]

    min_pain: float | None = None
    mp_strike = np.nan

    for K in strikes:
        ce_pain = (
            ce_oi.index.map(lambda s: ce_oi.get(s, 0) * max(0.0, K - s))
        ).sum()
        pe_pain = (
            pe_oi.index.map(lambda s: pe_oi.get(s, 0) * max(0.0, s - K))
        ).sum()
        total = ce_pain + pe_pain

        if min_pain is None or total < min_pain:
            min_pain  = total
            mp_strike = K

    return mp_strike


# ── Per-symbol processing ─────────────────────────────────────────────────────

def _process_symbol(symbol: str) -> tuple[list[dict], list[dict]]:
    sym_dir = OPTIONS_DIR / symbol
    if not sym_dir.exists():
        return [], []

    pcr_rows = []
    mp_rows  = []

    for opt_path in sorted(sym_dir.glob("*_5min.csv")):
        # Extract expiry from filename: {SYMBOL}_options_{EXPIRY}_5min.csv
        try:
            expiry_str = opt_path.stem.split("_options_")[1].replace("_5min", "")
        except IndexError:
            continue

        try:
            df = pd.read_csv(opt_path, parse_dates=["timestamp"])
        except Exception:
            continue

        if df.empty or "open_interest" not in df.columns:
            continue

        # Fill any NaN OI with 0 for aggregation
        df["open_interest"] = pd.to_numeric(df["open_interest"], errors="coerce").fillna(0)
        df["date"]          = df["timestamp"].dt.date

        for date, day_df in df.groupby("date"):
            # Use the last bar of the day for each strike × type combination
            last_bar = (
                day_df.sort_values("timestamp")
                .groupby(["strike", "option_type"], as_index=False)
                .last()
            )

            pcr_data = _pcr(last_bar)
            pcr_rows.append({
                "date":    date,
                "symbol":  symbol,
                "expiry":  expiry_str,
                **pcr_data,
            })

            mp_strike = _max_pain(last_bar)
            mp_rows.append({
                "date":            date,
                "symbol":          symbol,
                "expiry":          expiry_str,
                "max_pain_strike": mp_strike,
            })

    return pcr_rows, mp_rows


def _write_csv(path: Path, rows: list[dict], dedup_cols: list[str]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    new_df = pd.DataFrame(rows).sort_values("date")
    if path.exists() and path.stat().st_size > 0:
        existing = pd.read_csv(path)
        combined = pd.concat([existing, new_df]).drop_duplicates(
            subset=dedup_cols, keep="last"
        ).sort_values("date")
    else:
        combined = new_df
    combined.to_csv(path, index=False)


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    progress.init(SCRIPT)

    symbols_with_options = [
        s for s in SYMBOLS if (OPTIONS_DIR / s).exists()
    ]

    if not symbols_with_options:
        print("[indicators] No options data found. Run options.py first.")
        return

    total = len(symbols_with_options)
    done  = sum(1 for s in symbols_with_options if progress.is_done(s))
    print(f"\n[indicators] {done}/{total} symbols already done. Starting...\n")

    start_ts = time.time()
    processed = 0

    for i, symbol in enumerate(symbols_with_options, 1):
        if progress.is_done(symbol):
            print(f"  [{i:02d}/{total}]  {symbol:<15}  SKIP")
            continue

        print(f"  [{i:02d}/{total}]  {symbol:<15}  computing ...", end="", flush=True)

        pcr_rows, mp_rows = _process_symbol(symbol)

        _write_csv(PCR_DIR      / f"{symbol}_pcr_daily.csv",      pcr_rows, ["date", "symbol", "expiry"])
        _write_csv(MAX_PAIN_DIR / f"{symbol}_max_pain_daily.csv",  mp_rows,  ["date", "symbol", "expiry"])

        progress.mark_done(symbol)
        processed += 1

        n_days = len(set(r["date"] for r in pcr_rows))
        elapsed = time.time() - start_ts
        rate    = processed / elapsed if elapsed > 0 else 0
        eta_s   = (total - done - processed) / rate if rate > 0 else 0
        print(f"  {n_days} days × {len(set(r['expiry'] for r in pcr_rows))} expiries  |  ETA {_fmt(eta_s)}")

    print(f"\n[indicators] Done. {progress.count_done()}/{total} symbols complete.")


def _fmt(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s   = divmod(rem, 60)
    return f"{h}h {m:02d}m {s:02d}s" if h else f"{m}m {s:02d}s"


if __name__ == "__main__":
    main()
