"""
_auth.py — Kite Connect authentication with daily token caching.

The Kite access token must be refreshed once per trading day via a browser
login. This module handles the full flow and persists the token to disk so
the user only needs to log in once per day regardless of how many scripts
they run.
"""
import json
import os
from datetime import datetime
from pathlib import Path

import pytz
from dotenv import load_dotenv
from kiteconnect import KiteConnect

load_dotenv()

_TOKEN_FILE = Path(__file__).parent / "progress" / "token.json"
_IST = pytz.timezone("Asia/Kolkata")


def get_kite_client() -> KiteConnect:
    """Return a fully authenticated KiteConnect instance."""
    api_key    = os.getenv("KITE_API_KEY", "").strip()
    api_secret = os.getenv("KITE_API_SECRET", "").strip()

    if not api_key or not api_secret:
        raise RuntimeError(
            "KITE_API_KEY and KITE_API_SECRET must be set in the .env file."
        )

    kite  = KiteConnect(api_key=api_key)
    today = datetime.now(_IST).date().isoformat()

    cached = _load_token()
    if cached and cached.get("date") == today:
        kite.set_access_token(cached["access_token"])
        print(f"[auth] Reusing today's cached token ({today} IST).")
        return kite

    # Token missing or from a previous day — require fresh login
    print()
    print("=" * 60)
    print("[auth] Access token missing or expired. Login required.")
    print("=" * 60)
    print(f"\n  1. Open this URL in your browser:\n")
    print(f"     {kite.login_url()}\n")
    print("  2. Log in with your Zerodha credentials.")
    print("  3. After redirect, copy the 'request_token' value")
    print("     from the URL bar (it looks like a long random string).")
    print()

    request_token = input("  Paste request_token here and press Enter: ").strip()

    session_data = kite.generate_session(request_token, api_secret=api_secret)
    access_token = session_data["access_token"]
    kite.set_access_token(access_token)

    _save_token(access_token, today)
    print(f"\n[auth] Authenticated successfully. Token cached for today ({today}).\n")
    return kite


def _save_token(access_token: str, date: str) -> None:
    _TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    _TOKEN_FILE.write_text(
        json.dumps({"access_token": access_token, "date": date}, indent=2)
    )


def _load_token() -> dict | None:
    if not _TOKEN_FILE.exists():
        return None
    try:
        return json.loads(_TOKEN_FILE.read_text())
    except Exception:
        return None


if __name__ == "__main__":
    kite = get_kite_client()
    profile = kite.profile()
    print(f"[auth] Logged in as: {profile['user_name']} ({profile['email']})")
