#!/usr/bin/env python3
"""
greeks.py — Compute Black-Scholes IV and Greeks for all downloaded options data.

Usage:
    python greeks.py

No API calls.  Reads options + equity CSVs, fills in the Greek columns,
and overwrites each options CSV.

Stop anytime with Ctrl+C.  Restart to resume — completed files are skipped.

Output: modifies data/options/{SYMBOL}/{SYMBOL}_options_{EXPIRY}_5min.csv
Added columns: implied_volatility, delta, gamma, theta, vega, rho

Model: Black-Scholes European (standard approximation for NSE equity options).
IV is solved numerically using Brent's method (scipy.optimize.brentq).
All other Greeks are computed analytically from the solved IV.
"""
import logging
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.stats import norm

import _progress as progress
from _config import EQUITY_DIR, OPTIONS_DIR, RISK_FREE_RATE

SCRIPT  = "greeks"
log     = logging.getLogger(__name__)
_R      = RISK_FREE_RATE

logging.basicConfig(
    level=logging.WARNING,
    format="%(levelname)s %(message)s",
)


# ── Black-Scholes core ────────────────────────────────────────────────────────

def _bs_price(S: float, K: float, T: float, r: float, sigma: float, opt: str) -> float:
    if T <= 0 or sigma <= 0 or S <= 0 or K <= 0:
        return 0.0
    sqrt_T = np.sqrt(T)
    d1 = (np.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * sqrt_T)
    d2 = d1 - sigma * sqrt_T
    if opt == "CE":
        return float(S * norm.cdf(d1) - K * np.exp(-r * T) * norm.cdf(d2))
    else:
        return float(K * np.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1))


def _compute_iv(market_price: float, S: float, K: float, T: float, opt: str) -> float:
    if market_price <= 0 or S <= 0 or K <= 0 or T <= 0:
        return np.nan
    # Intrinsic value check — BS can't produce a price below intrinsic
    intrinsic = max(0.0, S - K) if opt == "CE" else max(0.0, K - S)
    if market_price <= intrinsic:
        return np.nan
    try:
        return brentq(
            lambda sigma: _bs_price(S, K, T, _R, sigma, opt) - market_price,
            1e-6, 20.0, xtol=1e-6, maxiter=200,
        )
    except (ValueError, RuntimeError):
        return np.nan


def _compute_greeks_vectorized(
    S: np.ndarray,
    K: np.ndarray,
    T: np.ndarray,
    sigma: np.ndarray,
    is_call: np.ndarray,
) -> dict[str, np.ndarray]:
    """Fully vectorized Greek computation after IV is known."""
    valid = (sigma > 0) & (T > 0) & (S > 0) & (K > 0) & ~np.isnan(sigma)

    delta = np.full_like(S, np.nan)
    gamma = np.full_like(S, np.nan)
    theta = np.full_like(S, np.nan)
    vega  = np.full_like(S, np.nan)
    rho   = np.full_like(S, np.nan)

    if not valid.any():
        return dict(delta=delta, gamma=gamma, theta=theta, vega=vega, rho=rho)

    Sv     = S[valid];  Kv = K[valid];  Tv = T[valid];  sv = sigma[valid]
    sqrt_T = np.sqrt(Tv)
    d1 = (np.log(Sv / Kv) + (_R + 0.5 * sv ** 2) * Tv) / (sv * sqrt_T)
    d2 = d1 - sv * sqrt_T

    n_d1  = norm.pdf(d1)
    N_d1  = norm.cdf(d1)
    N_d2  = norm.cdf(d2)
    N_nd1 = norm.cdf(-d1)
    N_nd2 = norm.cdf(-d2)
    disc  = np.exp(-_R * Tv)

    call_mask = is_call[valid]

    g = n_d1 / (Sv * sv * sqrt_T)
    v = Sv * sqrt_T * n_d1 / 100

    d_val = np.where(call_mask, N_d1, N_d1 - 1)
    t_val = np.where(
        call_mask,
        (-Sv * n_d1 * sv / (2 * sqrt_T) - _R * Kv * disc * N_d2) / 365,
        (-Sv * n_d1 * sv / (2 * sqrt_T) + _R * Kv * disc * N_nd2) / 365,
    )
    r_val = np.where(
        call_mask,
         Kv * Tv * disc * N_d2  / 100,
        -Kv * Tv * disc * N_nd2 / 100,
    )

    delta[valid] = d_val
    gamma[valid] = g
    theta[valid] = t_val
    vega[valid]  = v
    rho[valid]   = r_val

    return dict(delta=delta, gamma=gamma, theta=theta, vega=vega, rho=rho)


# ── Per-file enrichment ───────────────────────────────────────────────────────

def _enrich_file(opt_path: Path, eq_path: Path) -> int:
    """
    Read one options CSV, compute IV + Greeks using the equity CSV for
    underlying prices, overwrite the file.  Returns number of rows processed.
    """
    opt_df = pd.read_csv(opt_path, parse_dates=["timestamp"])
    eq_df  = pd.read_csv(eq_path,  parse_dates=["timestamp"])

    if opt_df.empty or eq_df.empty:
        return 0

    # Align timestamps: nearest equity close for each option bar
    eq_df = eq_df.sort_values("timestamp").set_index("timestamp")
    eq_close = eq_df["close"]

    opt_df = opt_df.sort_values("timestamp").reset_index(drop=True)

    # Vectorised nearest-index lookup
    opt_ts = opt_df["timestamp"].values
    eq_idx = eq_close.index.searchsorted(opt_ts, side="left")
    eq_idx = np.clip(eq_idx, 0, len(eq_close) - 1)
    S_arr  = eq_close.iloc[eq_idx].values.astype(float)

    # Time to expiry (in years)
    expiry_dates = pd.to_datetime(opt_df["expiry"])
    T_arr = ((expiry_dates - opt_df["timestamp"]).dt.days / 365).values
    T_arr = np.clip(T_arr, 0, None)

    K_arr     = opt_df["strike"].values.astype(float)
    price_arr = opt_df["close"].values.astype(float)
    type_arr  = opt_df["option_type"].values

    # IV: row-by-row (Brent's method cannot be vectorised)
    iv_arr = np.array([
        _compute_iv(price_arr[j], S_arr[j], K_arr[j], T_arr[j], type_arr[j])
        for j in range(len(opt_df))
    ])

    is_call = type_arr == "CE"
    greeks  = _compute_greeks_vectorized(S_arr, K_arr, T_arr, iv_arr, is_call)

    opt_df["implied_volatility"] = iv_arr
    for col, vals in greeks.items():
        opt_df[col] = vals

    opt_df.to_csv(opt_path, index=False)
    return len(opt_df)


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    progress.init(SCRIPT)

    opt_files = sorted(OPTIONS_DIR.glob("*/*_5min.csv"))
    total     = len(opt_files)

    if total == 0:
        print("[greeks] No options CSV files found. Run options.py first.")
        return

    done_count = sum(1 for f in opt_files if progress.is_done(f.stem))
    print(f"\n[greeks] {done_count}/{total} files already enriched. Starting...\n")

    start_ts = time.time()
    enriched = 0

    for i, opt_path in enumerate(opt_files, 1):
        key = opt_path.stem

        if progress.is_done(key):
            print(f"  [{i:04d}/{total}]  {opt_path.name:<55}  SKIP")
            continue

        symbol  = opt_path.parent.name
        eq_path = EQUITY_DIR / symbol / f"{symbol}_equity_5min.csv"

        if not eq_path.exists():
            print(
                f"  [{i:04d}/{total}]  {opt_path.name:<55}  "
                f"WARN  equity CSV missing ({symbol}) — skipping"
            )
            continue

        print(f"  [{i:04d}/{total}]  {opt_path.name:<55}  computing ...", end="", flush=True)

        try:
            n_rows = _enrich_file(opt_path, eq_path)
        except Exception as exc:
            print(f"  ERROR: {exc}")
            log.exception("Failed to enrich %s", opt_path)
            continue

        progress.mark_done(key)
        enriched += 1

        elapsed = time.time() - start_ts
        rate    = enriched / elapsed if elapsed > 0 else 0
        remaining = total - done_count - enriched
        eta_s   = remaining / rate if rate > 0 else 0
        print(f"  {n_rows:>8,} rows  |  ETA {_fmt(eta_s)}")

    print(f"\n[greeks] Done. {progress.count_done()}/{total} files enriched.")


def _fmt(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s   = divmod(rem, 60)
    return f"{h}h {m:02d}m {s:02d}s" if h else f"{m}m {s:02d}s"


if __name__ == "__main__":
    main()
