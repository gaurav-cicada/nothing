"""
_storage.py — CSV persistence with append-and-deduplicate semantics.

All scripts call save_df() to write data. If the file already exists,
new rows are merged with existing ones and duplicates removed so that
a resumed download never creates duplicate entries.
"""
from pathlib import Path

import pandas as pd


def save_df(filepath: Path, df: pd.DataFrame, dedup_cols: list[str]) -> None:
    """
    Append df to filepath, deduplicate on dedup_cols, sort by timestamp,
    and overwrite the file.  Creates parent directories as needed.
    """
    if df is None or df.empty:
        return

    filepath.parent.mkdir(parents=True, exist_ok=True)

    if filepath.exists() and filepath.stat().st_size > 0:
        try:
            existing = pd.read_csv(filepath, parse_dates=["timestamp"])
        except Exception:
            existing = pd.DataFrame()
        combined = pd.concat([existing, df], ignore_index=True)
    else:
        combined = df.copy()

    # Keep the latest version of any duplicate key
    combined = (
        combined
        .drop_duplicates(subset=dedup_cols, keep="last")
        .sort_values("timestamp")
        .reset_index(drop=True)
    )

    combined.to_csv(filepath, index=False)
