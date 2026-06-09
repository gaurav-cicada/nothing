"""
_config.py — Central configuration for all data fetching scripts.
Edit this file to change symbols, date range, or strike range.
"""
from pathlib import Path

# ── Paths ────────────────────────────────────────────────────────────────────
BASE_DIR     = Path(__file__).parent
DATA_DIR     = BASE_DIR / "data"
PROGRESS_DIR = BASE_DIR / "progress"

EQUITY_DIR      = DATA_DIR / "equity"
FUTURES_DIR     = DATA_DIR / "futures"
OPTIONS_DIR     = DATA_DIR / "options"
MARKET_DIR      = DATA_DIR / "market"

# ── Symbols (81 unique; duplicates from user input removed) ──────────────────
SYMBOLS = [
    "HINDZINC",   "CGPOWER",    "TCS",        "TATAELXSI",  "PNBHOUSING",
    "EXIDEIND",   "COALINDIA",  "ADANIPOWER",  "AUROPHARMA", "BAJAJ-AUTO",
    "TVSMOTOR",   "ANGELONE",   "TECHM",       "CROMPTON",   "HINDALCO",
    "HCLTECH",    "BHARTIARTL", "DALBHARAT",   "BHEL",       "MARICO",
    "GODREJPROP", "NATIONALUM", "ONGC",        "TATAPOWER",  "PPLPHARMA",
    "BRITANNIA",  "FORTIS",     "RECLTD",      "COLPAL",     "ICICIGI",
    "MPHASIS",    "TORNTPHARM", "MAZDOCK",     "MFSL",       "HUDCO",
    "PIIND",      "JINDALSTEL", "JSWSTEEL",    "TATATECH",   "BANDHANBNK",
    "HAVELLS",    "TATASTEEL",  "HDFCLIFE",    "LAURUSLABS", "PERSISTENT",
    "KPITTECH",   "ABB",        "DIXON",       "BANKBARODA", "POWERGRID",
    "ITC",        "TIINDIA",    "ETERNAL",     "GLENMARK",   "SOLARINDS",
    "PAYTM",      "NAUKRI",     "KALYANKJIL",  "PRESTIGE",   "FEDERALBNK",
    "AXISBANK",   "CUMMINSIND", "OIL",         "BOSCHLTD",   "HINDPETRO",
    "EICHERMOT",  "RVNL",       "IIFL",        "MCX",        "HDFCAMC",
    "ASTRAL",     "MAXHEALTH",  "NBCC",        "GMRAIRPORT", "ICICIPRULI",
    "LTF",        "BIOCON",     "INDIANB",     "MANAPPURAM", "ASHOKLEY",
    "SIEMENS",
]

# ── Date range (1 year ending today) ─────────────────────────────────────────
DATE_FROM = "2025-12-10"   # inclusive  (6 months back from today)
DATE_TO   = "2026-06-10"   # inclusive

# ── Kite API settings ─────────────────────────────────────────────────────────
INTERVAL         = "5minute"
CHUNK_DAYS       = 58       # Kite allows max 60 days of minute data per request
RATE_LIMIT_SLEEP = 0.35     # seconds between requests  (< 3 req/sec limit)
MAX_RETRIES      = 5        # per chunk before giving up

# ── Options strike range ──────────────────────────────────────────────────────
# ATM ± OTM_STRIKE_RANGE strikes are fetched.
# 5  → ~15 GB data, ~14 h download
# 10 → ~30 GB data, ~29 h download
# Increase only if you need deeper OTM coverage.
OTM_STRIKE_RANGE = 5

# ── Greeks ────────────────────────────────────────────────────────────────────
RISK_FREE_RATE = 0.065      # 6.5% — Indian 91-day T-bill proxy
