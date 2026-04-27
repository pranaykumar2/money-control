"""
main.py — MC Screener Bot entry point.

Polls the MoneyControl Rapid Results API at two intervals:
  A) Check for NEW results     (default: every 5 min)
  B) Check for UPDATED results (default: every 15 min)

Renders professional card images via Pillow and delivers them
to a Telegram channel.
"""

import os
import signal
import time
import logging
from logging.handlers import RotatingFileHandler
from apscheduler.schedulers.background import BackgroundScheduler

from config import (
    BOT_TOKEN, CHAT_ID,
    POLL_INTERVAL_A, POLL_INTERVAL_B,
    DB_PATH, PURGE_DAYS,
)
from api.fetcher import fetch_latest_results, today
from api import fetcher as _fetcher_mod
from db.store import Store
from telegram.sender import TelegramSender
from renderer.card import generate_result_card


# ── Logging ───────────────────────────────────────────────────────────────────
def _setup_logging():
    fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    handlers = [
        RotatingFileHandler(
            "bot.log", maxBytes=5 * 1024 * 1024, backupCount=2, encoding="utf-8",
        ),
        logging.StreamHandler(),
    ]
    logging.basicConfig(level=logging.INFO, format=fmt, handlers=handlers)

_setup_logging()
logger = logging.getLogger(__name__)


# ── Globals ───────────────────────────────────────────────────────────────────
store  = Store(DB_PATH)
sender = TelegramSender(BOT_TOKEN, CHAT_ID) if BOT_TOKEN and CHAT_ID else None
os.makedirs("cache", exist_ok=True)

# Scheduler reference — set in main(), used by signal handler
_scheduler: BackgroundScheduler | None = None


# ═════════════════════════════════════════════════════════════════════════════
# CORE PROCESSING
# ═════════════════════════════════════════════════════════════════════════════

def _has_changed(old: dict, new: dict) -> bool:
    """Detect meaningful changes between stored and fresh data."""
    # Compare LTP and change%
    for field in ("ltp", "changeP"):
        if old.get(field) != new.get(field):
            return True

    # Compare quarterData arrays (financial metrics)
    old_qd = old.get("quarterData") or []
    new_qd = new.get("quarterData") or []
    if len(old_qd) != len(new_qd):
        return True
    for old_row, new_row in zip(old_qd, new_qd):
        if old_row != new_row:
            return True

    return False


def _build_fallback_text(data: dict, is_update: bool = False) -> str:
    """Build a plain-text Telegram fallback when card rendering fails."""
    prefix     = "UPDATED RESULT" if is_update else "NEW RESULT"
    name       = data.get("stockName", "Unknown")
    table_hdr  = data.get("tableHeader", [])
    qtr        = table_hdr[0] if table_hdr else "N/A"

    quarter_data = data.get("quarterData", [])
    metric_str = "Metrics updated."
    # Try to extract revenue growth
    if quarter_data and len(quarter_data) > 0 and len(quarter_data[0]) > 3:
        growth = quarter_data[0][3]
        try:
            g = float(str(growth).replace(",", ""))
            metric_str = f"Revenue Growth: {'+' if g >= 0 else ''}{g:.2f}% YoY"
        except (ValueError, TypeError):
            pass

    return f"<b>{prefix}</b>\n<b>{name}</b>\nQuarter: {qtr}\n{metric_str}"


def _render_and_send(res: dict, is_update: bool, asset_id: str):
    """Render a card image and send it. Falls back to text if render fails."""
    suffix   = "upd" if is_update else "new"
    img_path = f"cache/card_{suffix}_{asset_id}.jpg"

    try:
        generate_result_card(res, is_update=is_update, output_path=img_path)
    except Exception as exc:
        logger.error(f"Card render failed for {asset_id}: {exc}")
        if sender:
            sender.send_message(_build_fallback_text(res, is_update))
        return

    if sender:
        ok = sender.send_photo(img_path)
        if not ok:
            logger.warning(f"Photo send failed for {asset_id}, sending text fallback.")
            sender.send_message(_build_fallback_text(res, is_update))
    else:
        logger.info(f"No Telegram sender — card saved to {img_path}")


def _process_single(res: dict, check_updates: bool):
    """
    Handle one result dict.
      check_updates=False → new-result pass (send if not seen before)
      check_updates=True  → update-diff pass (send if metrics changed)
    """
    asset_id = res.get("scID")
    table_hdr = res.get("tableHeader", [])
    qtr       = table_hdr[0] if table_hdr else "N/A"
    name      = res.get("stockName", asset_id)

    if not asset_id or not qtr:
        return

    # Use today as the fetch date for deduplication
    fetch_date = today()
    old = store.get_result(asset_id, qtr, fetch_date=fetch_date)

    if old is None:
        if check_updates:
            return
        logger.info(f"  [NEW] {name} ({qtr})")
        _render_and_send(res, is_update=False, asset_id=asset_id)
        store.save_result(asset_id, qtr, res, fetch_date=fetch_date)

    else:
        if not check_updates:
            return
        if _has_changed(old, res):
            logger.info(f"  [UPDATED] {name} ({qtr})")
            _render_and_send(res, is_update=True, asset_id=asset_id)
            store.save_result(asset_id, qtr, res, fetch_date=fetch_date)


# ═════════════════════════════════════════════════════════════════════════════
# SCHEDULED JOBS
# ═════════════════════════════════════════════════════════════════════════════

def poll_new_results():
    """Fetch latest page and send any results not yet seen today."""
    logger.info("--- Polling new results ---")
    try:
        results = fetch_latest_results(limit=9, paginate=False)
    except Exception as exc:
        logger.error(f"Fetch failed: {exc}")
        return
    logger.info(f"API returned {len(results)} result(s).")
    for res in results:
        _process_single(res, check_updates=False)


def poll_updated_results():
    """Fetch all results and diff against stored copies."""
    logger.info("--- Checking for updated results ---")
    try:
        results = fetch_latest_results(limit=50, paginate=True)
    except Exception as exc:
        logger.error(f"Fetch failed: {exc}")
        return
    logger.info(f"API returned {len(results)} result(s) for diff check.")
    for res in results:
        _process_single(res, check_updates=True)


def daily_purge():
    """Delete records older than PURGE_DAYS to keep the DB bounded."""
    deleted = store.purge_old(keep_days=PURGE_DAYS)
    if deleted:
        logger.info(f"Purged {deleted} old record(s) (>{PURGE_DAYS} days).")


# ═════════════════════════════════════════════════════════════════════════════
# SHUTDOWN
# ═════════════════════════════════════════════════════════════════════════════

def _shutdown(signum=None, frame=None):
    """Graceful shutdown — called by signal handler or KeyboardInterrupt."""
    sig_name = signal.Signals(signum).name if signum else "KeyboardInterrupt"
    logger.info(f"Received {sig_name} — shutting down...")

    if _scheduler:
        _scheduler.shutdown(wait=False)

    _fetcher_mod.close()

    if sender:
        sender.close()

    logger.info("Bot stopped.")
    raise SystemExit(0)


# ═════════════════════════════════════════════════════════════════════════════
# ENTRY POINT
# ═════════════════════════════════════════════════════════════════════════════

def main():
    global _scheduler

    # ── Startup banner ────────────────────────────────────────────────────
    logger.info("=" * 56)
    logger.info("MC Screener Bot starting up")
    logger.info(f"  Poll interval A (new):     {POLL_INTERVAL_A}s")
    logger.info(f"  Poll interval B (updates): {POLL_INTERVAL_B}s")
    logger.info(f"  DB purge threshold:        {PURGE_DAYS} days")
    logger.info(f"  Records in DB:             {store.count()}")
    logger.info("=" * 56)

    # ── Signal handlers (SIGTERM for Docker/systemd, SIGINT for Ctrl+C) ──
    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT,  _shutdown)

    # ── Telegram health check ─────────────────────────────────────────────
    if not BOT_TOKEN or not CHAT_ID:
        logger.warning("BOT_TOKEN or CHAT_ID not set — running in DB-only mode (no Telegram).")
    else:
        if sender and sender.test_connection():
            logger.info("Telegram connection OK.")
        else:
            logger.error("Telegram health check FAILED. Check BOT_TOKEN and CHAT_ID in .env")

    # ── Scheduler ─────────────────────────────────────────────────────────
    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.add_job(
        poll_new_results, "interval",
        seconds=POLL_INTERVAL_A, max_instances=1, id="poll_new",
    )
    _scheduler.add_job(
        poll_updated_results, "interval",
        seconds=POLL_INTERVAL_B, max_instances=1, id="poll_updates",
    )
    _scheduler.add_job(
        daily_purge, "cron",
        hour=3, minute=0, id="daily_purge",
    )
    _scheduler.start()
    logger.info("Entering live watch mode...")

    # Run once immediately so results appear right away
    poll_new_results()

    # Block until signal
    try:
        while True:
            time.sleep(1)
    except (KeyboardInterrupt, SystemExit):
        _shutdown()


if __name__ == "__main__":
    main()