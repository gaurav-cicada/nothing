#!/usr/bin/env python3
"""
nse_data.py — Fetch FII/DII activity and Participant OI from NSE website.

Usage:
    python nse_data.py

No Kite API calls.  Fully independent of equity/futures/options scripts.
Stop anytime with Ctrl+C; restart to resume — completed dates are skipped.

Output:
    data/market/fii_dii/fii_dii_daily.csv
        date, fii_buy, fii_sell, fii_net, dii_buy, dii_sell, dii_net

    data/market/participant_oi/participant_oi_daily.csv
        date, segment, fii_long, fii_short, dii_long, dii_short,
        client_long, client_short, pro_long, pro_short
        (client_* columns = Retail Positioning)

Note: NSE blocks unauthenticated API calls.  This script mimics a browser
      session by hitting the NSE homepage first to obtain session cookies.
      The session is refreshed every BATCH days.  Add a delay if you see
      repeated 401/403 responses.
"""
import logging
import time
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import requests

import _progress as progress
from _config import DATE_FROM, DATE_TO, MARKET_DIR

SCRIPT = "nse"
log    = logging.getLogger(__name__)

FII_DII_PATH   = MARKET_DIR / "fii_dii"      / "fii_dii_daily.csv"
PART_OI_PATH   = MARKET_DIR / "participant_oi" / "participant_oi_daily.csv"

NSE_BASE = "https://www.nseindia.com"

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept":           "application/json, text/plain, */*",
    "Accept-Language":  "en-US,en;q=0.9",
    "Referer":          "https://www.nseindia.com/",
    "X-Requested-With": "XMLHttpRequest",
    "Connection":       "keep-alive",
}

# Refresh NSE session every N days to avoid cookie expiry
_SESSION_REFRESH_EVERY = 15
# Seconds between NSE requests (rate limit is strict)
_SLEEP = 1.5


# ── Session management ────────────────────────────────────────────────────────

def _new_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(_HEADERS)
    adaptor = requests.adapters.HTTPAdapter(max_retries=3)
    s.mount("https://", adaptor)
    # Hit homepage to capture session cookies
    try:
        s.get(NSE_BASE, timeout=20)
        time.sleep(1.0)
        s.get(f"{NSE_BASE}/market-data/securities-available-for-trading", timeout=20)
        time.sleep(1.0)
    except requests.RequestException as e:
        log.warning("Session init warning: %s", e)
    return s


# ── FII / DII ─────────────────────────────────────────────────────────────────

def _fetch_fii_dii(session: requests.Session, date_str: str) -> dict | None:
    # NSE API expects DD-MM-YYYY
    d        = datetime.strptime(date_str, "%Y-%m-%d")
    nse_date = d.strftime("%d-%m-%Y")
    url      = f"{NSE_BASE}/api/fiidiiTradeReact"
    try:
        resp = session.get(url, params={"date": nse_date}, timeout=20)
        if resp.status_code != 200:
            log.debug("FII/DII %s → HTTP %s", date_str, resp.status_code)
            return None
        data = resp.json()
    except Exception as e:
        log.warning("FII/DII fetch error (%s): %s", date_str, e)
        return None

    row: dict = {"date": date_str}
    for item in data:
        cat = str(item.get("category", "")).upper()
        if "FII" in cat or "FPI" in cat:
            row["fii_buy"]  = item.get("buyValue",  0)
            row["fii_sell"] = item.get("sellValue", 0)
            row["fii_net"]  = item.get("netValue",  0)
        elif "DII" in cat:
            row["dii_buy"]  = item.get("buyValue",  0)
            row["dii_sell"] = item.get("sellValue", 0)
            row["dii_net"]  = item.get("netValue",  0)

    # Only return if we got at least one side
    if len(row) > 1:
        return row
    return None


# ── Participant OI ────────────────────────────────────────────────────────────

def _fetch_participant_oi(session: requests.Session, date_str: str) -> list[dict] | None:
    url = f"{NSE_BASE}/api/FuturesParticipantsOI"
    try:
        resp = session.get(url, params={"type": "ALL", "date": date_str}, timeout=20)
        if resp.status_code != 200:
            log.debug("Participant OI %s → HTTP %s", date_str, resp.status_code)
            return None
        payload = resp.json()
    except Exception as e:
        log.warning("Participant OI fetch error (%s): %s", date_str, e)
        return None

    rows: list[dict] = []
    for item in payload.get("data", payload if isinstance(payload, list) else []):
        rows.append({
            "date":         date_str,
            "segment":      item.get("clientType", item.get("category", "")),
            "fii_long":     item.get("FII_LONG",    item.get("fiiLong",   0)),
            "fii_short":    item.get("FII_SHORT",   item.get("fiiShort",  0)),
            "dii_long":     item.get("DII_LONG",    item.get("diiLong",   0)),
            "dii_short":    item.get("DII_SHORT",   item.get("diiShort",  0)),
            "client_long":  item.get("CLIENT_LONG", item.get("clientLong",  0)),
            "client_short": item.get("CLIENT_SHORT",item.get("clientShort", 0)),
            "pro_long":     item.get("PRO_LONG",    item.get("proLong",   0)),
            "pro_short":    item.get("PRO_SHORT",   item.get("proShort",  0)),
        })
    return rows if rows else None


# ── CSV helpers ───────────────────────────────────────────────────────────────

def _append_csv(path: Path, rows: list[dict], dedup_col: str = "date") -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    new_df = pd.DataFrame(rows)
    if path.exists() and path.stat().st_size > 0:
        try:
            existing = pd.read_csv(path)
            combined = (
                pd.concat([existing, new_df])
                .drop_duplicates(subset=[dedup_col], keep="last")
                .sort_values(dedup_col)
            )
        except Exception:
            combined = new_df
    else:
        combined = new_df
    combined.to_csv(path, index=False)


# ── Trading day generator ─────────────────────────────────────────────────────

def _trading_days(from_str: str, to_str: str) -> list[str]:
    """Return Mon–Fri dates in range (does not exclude public holidays)."""
    dt  = datetime.strptime(from_str, "%Y-%m-%d")
    end = datetime.strptime(to_str,   "%Y-%m-%d")
    out = []
    while dt <= end:
        if dt.weekday() < 5:  # Mon = 0 … Fri = 4
            out.append(dt.strftime("%Y-%m-%d"))
        dt += timedelta(days=1)
    return out


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    progress.init(SCRIPT)

    days  = _trading_days(DATE_FROM, DATE_TO)
    total = len(days)
    done  = sum(1 for d in days if progress.is_done(d))
    print(f"\n[nse_data] {done}/{total} trading days already fetched. Starting...\n")

    session   = _new_session()
    fii_buf:  list[dict] = []
    part_buf: list[dict] = []
    fetched   = 0

    for i, date_str in enumerate(days, 1):
        if progress.is_done(date_str):
            continue

        print(f"  [{i:03d}/{total}]  {date_str}", end="", flush=True)

        fii_row = _fetch_fii_dii(session, date_str)
        if fii_row:
            fii_buf.append(fii_row)
            print("  FII/DII ✓", end="")
        else:
            print("  FII/DII –", end="")

        time.sleep(_SLEEP)

        part = _fetch_participant_oi(session, date_str)
        if part:
            part_buf.extend(part)
            print("  OI ✓", end="")
        else:
            print("  OI –", end="")

        progress.mark_done(date_str)
        fetched += 1
        print()

        # Flush buffers and refresh session periodically
        if fetched % _SESSION_REFRESH_EVERY == 0:
            _append_csv(FII_DII_PATH,  fii_buf,  dedup_col="date")
            _append_csv(PART_OI_PATH,  part_buf, dedup_col="date")
            fii_buf.clear()
            part_buf.clear()
            print(f"\n  [nse_data] Refreshing NSE session ...\n")
            session = _new_session()

        time.sleep(_SLEEP)

    # Final flush
    _append_csv(FII_DII_PATH,  fii_buf,  dedup_col="date")
    _append_csv(PART_OI_PATH,  part_buf, dedup_col="date")

    print(f"\n[nse_data] Done. {progress.count_done()}/{total} trading days complete.")


if __name__ == "__main__":
    main()
