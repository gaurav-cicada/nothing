"""
_fetcher.py — Rate-limited historical data fetcher with retry and chunking.

Kite limits minute-level historical data to ~60 days per request and
roughly 3 requests per second. This module handles chunking, sleeping,
and exponential backoff transparently.
"""
import logging
import time
from datetime import datetime, timedelta
from typing import Optional

import pandas as pd
from kiteconnect import KiteConnect
from kiteconnect.exceptions import (
    DataException,
    GeneralException,
    NetworkException,
    TokenException,
)

from _config import CHUNK_DAYS, MAX_RETRIES, RATE_LIMIT_SLEEP

log = logging.getLogger(__name__)


def fetch_chunks(
    kite: KiteConnect,
    instrument_token: int,
    from_date: str,
    to_date: str,
    interval: str,
    oi: bool = False,
) -> pd.DataFrame:
    """
    Fetch historical OHLCV (+ optional OI) for the full date range,
    splitting automatically into CHUNK_DAYS windows.

    Returns a DataFrame with columns:
        timestamp, open, high, low, close, volume[, open_interest]
    or an empty DataFrame if no data is available.
    """
    start = datetime.strptime(from_date, "%Y-%m-%d")
    end   = datetime.strptime(to_date,   "%Y-%m-%d")

    if start > end:
        return pd.DataFrame()

    frames: list[pd.DataFrame] = []
    cursor = start

    while cursor <= end:
        chunk_end = min(cursor + timedelta(days=CHUNK_DAYS - 1), end)
        df = _fetch_one(kite, instrument_token, cursor, chunk_end, interval, oi)
        if df is not None and not df.empty:
            frames.append(df)
        cursor = chunk_end + timedelta(days=1)
        time.sleep(RATE_LIMIT_SLEEP)

    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def _fetch_one(
    kite: KiteConnect,
    token: int,
    from_dt: datetime,
    to_dt: datetime,
    interval: str,
    oi: bool,
    attempt: int = 0,
) -> Optional[pd.DataFrame]:
    """Single-chunk fetch with exponential backoff retry."""
    try:
        records = kite.historical_data(
            instrument_token=token,
            from_date=from_dt.strftime("%Y-%m-%d %H:%M:%S"),
            to_date=to_dt.strftime("%Y-%m-%d %H:%M:%S"),
            interval=interval,
            continuous=False,
            oi=oi,
        )
    except TokenException:
        # Access token expired — cannot recover without user interaction
        print(
            "\n[fetcher] ERROR: Access token expired mid-run.\n"
            "          Stop the script, run any script again to re-authenticate,\n"
            "          then restart — your progress is fully saved.\n"
        )
        raise

    except (NetworkException, DataException, GeneralException) as exc:
        if attempt >= MAX_RETRIES:
            log.warning(
                "Token %d chunk %s→%s failed after %d retries: %s",
                token, from_dt.date(), to_dt.date(), MAX_RETRIES, exc,
            )
            return pd.DataFrame()

        wait = min(0.5 * (2 ** attempt), 60.0)
        log.warning(
            "Token %d retry %d/%d (%s→%s): %s — waiting %.1fs",
            token, attempt + 1, MAX_RETRIES, from_dt.date(), to_dt.date(), exc, wait,
        )
        time.sleep(wait)
        return _fetch_one(kite, token, from_dt, to_dt, interval, oi, attempt + 1)

    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records)
    df.rename(columns={"date": "timestamp"}, inplace=True)
    if oi and "oi" in df.columns:
        df.rename(columns={"oi": "open_interest"}, inplace=True)

    # Ensure timestamp is tz-naive for consistent CSV storage
    if hasattr(df["timestamp"].dtype, "tz") and df["timestamp"].dt.tz is not None:
        df["timestamp"] = df["timestamp"].dt.tz_localize(None)

    return df
