"""
_instruments.py — Discover Kite instrument tokens for equity, futures, and options.

Important limitation: Kite's instruments API only returns currently active
contracts plus recently expired ones (typically last 1-2 months). Options
data older than that will not appear here. Equity and futures data covering
the full 1-year window are unaffected since their tokens remain stable.

The result is cached to progress/instruments_cache.json and reloaded on the
same calendar day to avoid hitting the API on every script run.
"""
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from kiteconnect import KiteConnect

from _config import DATE_FROM, DATE_TO, OTM_STRIKE_RANGE, PROGRESS_DIR, SYMBOLS

log = logging.getLogger(__name__)

_CACHE_FILE = PROGRESS_DIR / "instruments_cache.json"

# How far before expiry a futures/options contract is typically active
_CONTRACT_LIFE_DAYS = 90


def build_map(kite: KiteConnect) -> dict:
    """
    Returns a nested dict:
    {
      "TCS": {
        "equity_token": 2953217,
        "futures": [
          {"expiry": "2026-05-29", "token": 12345678},
          ...
        ],
        "options": {
          "2026-05-29": {
            3500.0: {"CE": token, "PE": token},
            3600.0: {"CE": token},
            ...
          },
          ...
        }
      },
      ...
    }
    """
    today = datetime.now().date().isoformat()
    cached = _load_cache()
    if cached and cached.get("date") == today:
        print("[instruments] Using cached instrument map (fetched today).")
        return cached["data"]

    print("[instruments] Fetching NSE + NFO instruments from Kite API...")
    nse_df = pd.DataFrame(kite.instruments("NSE"))
    nfo_df = pd.DataFrame(kite.instruments("NFO"))
    print(f"[instruments] NSE: {len(nse_df)} rows | NFO: {len(nfo_df)} rows")

    date_from = datetime.strptime(DATE_FROM, "%Y-%m-%d").date()
    date_to   = datetime.strptime(DATE_TO,   "%Y-%m-%d").date()

    symbol_set = set(SYMBOLS)
    result: dict = {sym: {"equity_token": None, "futures": [], "options": {}} for sym in SYMBOLS}

    # ── Equity tokens ──────────────────────────────────────────────────────────
    for _, row in nse_df.iterrows():
        sym = str(row.get("tradingsymbol", ""))
        if sym in symbol_set and str(row.get("instrument_type", "")) == "EQ":
            result[sym]["equity_token"] = int(row["instrument_token"])

    # ── Futures and Options from NFO ───────────────────────────────────────────
    for _, row in nfo_df.iterrows():
        # `name` in NFO is the underlying equity symbol (e.g. "RELIANCE")
        name = str(row.get("name", "")).strip()
        if name not in symbol_set:
            continue

        raw_expiry = row.get("expiry")
        if pd.isna(raw_expiry):
            continue

        # Normalise expiry to a date object
        if isinstance(raw_expiry, str):
            try:
                expiry = datetime.strptime(raw_expiry[:10], "%Y-%m-%d").date()
            except ValueError:
                continue
        elif hasattr(raw_expiry, "date"):
            expiry = raw_expiry.date() if isinstance(raw_expiry, datetime) else raw_expiry
        else:
            continue

        # Keep contracts whose active window overlaps with our date range:
        # contract is active from (expiry - _CONTRACT_LIFE_DAYS) to expiry
        contract_start = expiry - timedelta(days=_CONTRACT_LIFE_DAYS)
        if expiry < date_from or contract_start > date_to:
            continue

        expiry_str   = expiry.isoformat()
        inst_type    = str(row.get("instrument_type", ""))
        token        = int(row["instrument_token"])

        if inst_type == "FUT":
            result[name]["futures"].append({"expiry": expiry_str, "token": token})

        elif inst_type in ("CE", "PE"):
            strike = float(row.get("strike", 0))
            result[name]["options"].setdefault(expiry_str, {})
            result[name]["options"][expiry_str].setdefault(strike, {})
            result[name]["options"][expiry_str][strike][inst_type] = token

    # ── Filter options to ATM ± OTM_STRIKE_RANGE ──────────────────────────────
    # We use the midpoint of available strikes as an ATM proxy since we may
    # not have the underlying price yet.
    for sym in result:
        for expiry_str, strikes_dict in result[sym]["options"].items():
            all_strikes = sorted(strikes_dict.keys())
            n = len(all_strikes)
            if n == 0:
                continue
            mid = n // 2
            lo  = max(0, mid - OTM_STRIKE_RANGE)
            hi  = min(n, mid + OTM_STRIKE_RANGE + 1)
            kept = {all_strikes[i]: strikes_dict[all_strikes[i]] for i in range(lo, hi)}
            result[sym]["options"][expiry_str] = kept

    # ── Summary ────────────────────────────────────────────────────────────────
    missing_equity  = [s for s in SYMBOLS if result[s]["equity_token"] is None]
    missing_futures = [s for s in SYMBOLS if not result[s]["futures"]]
    missing_options = [s for s in SYMBOLS if not result[s]["options"]]

    if missing_equity:
        log.warning("No equity token found for: %s", missing_equity)
    if missing_futures:
        log.warning("No futures found for: %s", missing_futures)
    if missing_options:
        log.warning("No options found (may be outside active range): %s", missing_options)

    total_fut = sum(len(v["futures"]) for v in result.values())
    total_exp = sum(len(v["options"]) for v in result.values())
    print(
        f"[instruments] Equity tokens: {sum(1 for v in result.values() if v['equity_token'])} | "
        f"Futures contracts: {total_fut} | Option expiries: {total_exp}"
    )
    print(
        "[instruments] NOTE: Options are limited to currently active/recently expired"
        " contracts.\n"
        "              Contracts that expired >2 months ago will not appear here."
    )

    _save_cache(today, result)
    return result


def _load_cache() -> dict | None:
    if not _CACHE_FILE.exists():
        return None
    try:
        return json.loads(_CACHE_FILE.read_text())
    except Exception:
        return None


def _save_cache(date: str, data: dict) -> None:
    PROGRESS_DIR.mkdir(parents=True, exist_ok=True)
    _CACHE_FILE.write_text(json.dumps({"date": date, "data": data}, default=str, indent=2))
