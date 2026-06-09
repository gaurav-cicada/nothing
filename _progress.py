"""
_progress.py — Checkpoint system for resumable downloads.

Each runnable script (equity.py, futures.py, etc.) has its own JSON
checkpoint file in the progress/ directory. Completed items are recorded
immediately so a Ctrl+C or crash loses at most the current in-flight item.
"""
import json
import signal
from datetime import datetime
from pathlib import Path
from typing import Optional

from _config import PROGRESS_DIR

# Module-level state: supports one active script per process
_script_name: str = ""
_completed: set[str] = set()
_checkpoint_path: Optional[Path] = None


def init(script_name: str) -> None:
    """
    Call once at the top of each runnable script.
    Loads the existing checkpoint and registers a Ctrl+C handler that
    prints a clean exit message (progress is already saved per mark_done call).
    """
    global _script_name, _completed, _checkpoint_path

    _script_name    = script_name
    PROGRESS_DIR.mkdir(parents=True, exist_ok=True)
    _checkpoint_path = PROGRESS_DIR / f"{script_name}.json"
    _completed       = _load(_checkpoint_path)

    def _on_interrupt(sig, frame):
        count = len(_completed)
        print(f"\n[{script_name}] Interrupted. {count} items completed and saved.")
        print(f"[{script_name}] Resume by running the same script again — it will skip completed items.")
        raise SystemExit(0)

    signal.signal(signal.SIGINT, _on_interrupt)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _on_interrupt)


def is_done(key: str) -> bool:
    """Return True if this key has already been completed."""
    return key in _completed


def mark_done(key: str) -> None:
    """Mark a key as completed and persist immediately."""
    _completed.add(key)
    _flush()


def count_done() -> int:
    return len(_completed)


def _load(path: Path) -> set[str]:
    if not path.exists():
        return set()
    try:
        data = json.loads(path.read_text())
        return set(data.get("completed", []))
    except Exception:
        return set()


def _flush() -> None:
    if _checkpoint_path is None:
        return
    data = {
        "script":       _script_name,
        "completed":    sorted(_completed),
        "count":        len(_completed),
        "last_updated": datetime.now().isoformat(timespec="seconds"),
    }
    _checkpoint_path.write_text(json.dumps(data, indent=2))
