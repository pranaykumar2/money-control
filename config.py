"""
config.py — Centralised, validated configuration.

All environment variables are parsed, type-checked, and validated here at
import time.  If anything is missing or malformed the process prints a clear
diagnostic and exits immediately — no mysterious crash ten minutes later.
"""

import os
import sys
from dotenv import load_dotenv

load_dotenv()

_errors: list[str] = []


def _require(key: str) -> str:
    """Return a required env var or record an error."""
    val = os.getenv(key, "").strip()
    if not val:
        _errors.append(f"  ✗  {key} is required but not set in .env")
    return val


def _int_env(key: str, default: int, *, minimum: int = 1) -> int:
    """Return an integer env var with validation."""
    raw = os.getenv(key, "").strip()
    if not raw:
        return default
    try:
        val = int(raw)
        if val < minimum:
            _errors.append(f"  ✗  {key}={raw} — must be ≥ {minimum}")
            return default
        return val
    except ValueError:
        _errors.append(f"  ✗  {key}={raw!r} — not a valid integer")
        return default


# ── Telegram ──────────────────────────────────────────────────────────────────
BOT_TOKEN: str = _require("BOT_TOKEN")
CHAT_ID:   str = _require("CHAT_ID")

# ── Polling intervals (seconds) ──────────────────────────────────────────────
POLL_INTERVAL_A: int = _int_env("POLL_INTERVAL_A", default=300, minimum=30)
POLL_INTERVAL_B: int = _int_env("POLL_INTERVAL_B", default=900, minimum=60)

# ── Database ──────────────────────────────────────────────────────────────────
DB_PATH: str   = os.getenv("DB_PATH", "results.db").strip()
PURGE_DAYS: int = _int_env("PURGE_DAYS", default=90, minimum=7)

# ── Bail out if any env vars are invalid ──────────────────────────────────────
if _errors:
    print("\n╔══════════════════════════════════════════════════╗")
    print("║      MC Screener Bot — Configuration Error      ║")
    print("╠══════════════════════════════════════════════════╣")
    for e in _errors:
        print(f"║  {e:<47s}║")
    print("║                                                  ║")
    print("║  Fix the values above in your .env file and      ║")
    print("║  restart the bot.                                ║")
    print("╚══════════════════════════════════════════════════╝\n")
    sys.exit(1)
