import os
import sys
import time
import logging
import json
import datetime
from logging.handlers import RotatingFileHandler
from dotenv import load_dotenv
from apscheduler.schedulers.background import BackgroundScheduler

from api.fetcher import fetch_latest_results, today
from db.store import Store
from telegram.sender import TelegramSender
from renderer.card import generate_result_card

# ── Logging ───────────────────────────────────────────────────────────────────
def _setup_logging():
    fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    handlers = [
        RotatingFileHandler("bot.log", maxBytes=5 * 1024 * 1024, backupCount=2, encoding="utf-8"),
        logging.StreamHandler(),
    ]
    logging.basicConfig(level=logging.INFO, format=fmt, handlers=handlers)

_setup_logging()
logger = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
load_dotenv()

BOT_TOKEN    = os.getenv("BOT_TOKEN", "")
CHAT_ID      = os.getenv("CHAT_ID", "")
POLL_INT_A   = int(os.getenv("POLL_INTERVAL_A", "300"))
POLL_INT_B   = int(os.getenv("POLL_INTERVAL_B", "900"))
FILTER_TYPE  = os.getenv("FILTER_TYPE", "index")
FILTER_VALUE = json.loads(os.getenv("FILTER_VALUE", "[]"))

# ── Globals ───────────────────────────────────────────────────────────────────
store  = Store("results.db")
sender = TelegramSender(BOT_TOKEN, CHAT_ID) if BOT_TOKEN and CHAT_ID else None
os.makedirs("cache", exist_ok=True)


# ═════════════════════════════════════════════════════════════════════════════
# DATE PROMPT
# ═════════════════════════════════════════════════════════════════════════════

def _prompt_start_date() -> datetime.date:
    """
    Ask the user for a start date (dd-mm-yyyy).
    Press Enter to use today. Validates the input and rejects future dates.
    """
    print()
    print("┌─────────────────────────────────────────────────┐")
    print("│         ET Screener Bot — Date Selection        │")
    print("├─────────────────────────────────────────────────┤")
    print("│  Enter a start date to fetch historical data.   │")
    print("│  Press ENTER to start from today.               │")
    print("│  Format: dd-mm-yyyy  (e.g. 09-04-2026)         │")
    print("└─────────────────────────────────────────────────┘")

    while True:
        try:
            raw = input("  Start date: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            sys.exit(0)

        if not raw:
            chosen = today()
            print(f"  → Using today: {chosen.strftime('%d %b %Y')}\n")
            return chosen

        try:
            chosen = datetime.datetime.strptime(raw, "%d-%m-%Y").date()
        except ValueError:
            print("  ✗  Invalid format. Please use dd-mm-yyyy (e.g. 09-04-2026)")
            continue

        if chosen > today():
            print(f"  ✗  {chosen} is in the future. Please enter today or a past date.")
            continue

        print(f"  → Start date set to: {chosen.strftime('%d %b %Y')}\n")
        return chosen


# ═════════════════════════════════════════════════════════════════════════════
# CORE PROCESSING  (shared by catchup + live modes)
# ═════════════════════════════════════════════════════════════════════════════

def _has_changed(old: dict, new: dict) -> bool:
    for field in ("marketCap", "pe", "eps"):
        if old.get(field) != new.get(field):
            return True
    for key in ("salesData", "netProfitData"):
        old_d = old.get(key) or {}
        new_d = new.get(key) or {}
        if old_d.get("activeQuarter") != new_d.get("activeQuarter"):
            return True
        if old_d.get("growth") != new_d.get("growth"):
            return True
    return False


def _build_fallback_text(data: dict, is_update: bool = False) -> str:
    prefix     = "UPDATED RESULT" if is_update else "NEW RESULT"
    name       = data.get("assetName", "Unknown")
    qtr        = data.get("quarterName", "N/A")
    sales_d    = data.get("salesData") or {}
    growth     = sales_d.get("growth")
    metric_str = "Metrics updated."
    if growth not in (None, "", "NA"):
        try:
            g = float(growth)
            metric_str = f"Sales Growth: {'+' if g >= 0 else ''}{g:.2f}% YoY"
        except Exception:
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


def _process_single(res: dict, check_updates: bool, for_date: datetime.date):
    """
    Handle one result dict for a specific date.
      check_updates=False → new-result pass (send if not seen before for this date)
      check_updates=True  → update-diff pass (send if metrics changed)
    """
    asset_id = res.get("assetId")
    qtr      = res.get("quarterName")
    name     = res.get("assetName", asset_id)

    if not asset_id or not qtr:
        return

    old = store.get_result(asset_id, qtr, fetch_date=for_date)

    if old is None:
        if check_updates:
            return
        logger.info(f"  [NEW] {name} ({qtr})")
        _render_and_send(res, is_update=False, asset_id=asset_id)
        store.save_result(asset_id, qtr, res, fetch_date=for_date)

    else:
        if not check_updates:
            return
        if _has_changed(old, res):
            logger.info(f"  [UPDATED] {name} ({qtr})")
            _render_and_send(res, is_update=True, asset_id=asset_id)
            store.save_result(asset_id, qtr, res, fetch_date=for_date)


# ═════════════════════════════════════════════════════════════════════════════
# CATCHUP MODE
# ═════════════════════════════════════════════════════════════════════════════

def _catchup(start_date: datetime.date):
    """
    Sequentially fetch and send results for every date from start_date → yesterday.
    Skips dates that were already fully fetched (idempotent on re-run).
    """
    end_date  = today() - datetime.timedelta(days=1)
    cur       = start_date
    date_count = (end_date - start_date).days + 1

    if date_count <= 0:
        return  # start_date is today — nothing to catch up

    logger.info("=" * 56)
    logger.info(f"CATCHUP MODE: {start_date} → {end_date} ({date_count} day(s))")
    logger.info("=" * 56)


    day_num = 0
    while cur <= end_date:
        day_num += 1
        date_label = cur.strftime("%d %b %Y (%A)")

        # Skip if we already processed this date in a previous run
        if store.was_date_fetched(cur):
            existing = store.count_for_date(cur)
            logger.info(f"[{day_num}/{date_count}] {date_label} — already fetched ({existing} records), skipping.")
            cur += datetime.timedelta(days=1)
            continue

        logger.info(f"[{day_num}/{date_count}] Fetching {date_label} ...")

        results = fetch_latest_results(
            page_size=50,
            filter_type=FILTER_TYPE,
            filter_value=FILTER_VALUE,
            paginate=True,
            for_date=cur,
        )

        if not results:
            logger.info(f"  No results for {date_label} (market holiday / weekend / no declarations).")
            # Write a sentinel so we don't re-fetch this date on the next run.
            # We store a dummy row keyed to a special marker.
            store.save_result("__no_data__", "__no_data__", {"date": str(cur)}, fetch_date=cur)
            cur += datetime.timedelta(days=1)
            continue

        logger.info(f"  {len(results)} result(s) found.")
        for res in results:
            _process_single(res, check_updates=False, for_date=cur)

        # Small courtesy delay between days so we don't hammer the API
        time.sleep(1.5)
        cur += datetime.timedelta(days=1)

    logger.info("Catchup complete.")


# ═════════════════════════════════════════════════════════════════════════════
# LIVE WATCH MODE  (scheduled polling — same as before)
# ═════════════════════════════════════════════════════════════════════════════

def poll_new_results():
    target = today()
    logger.info(f"--- Polling new results for {target} ---")
    results = fetch_latest_results(
        page_size=10,
        filter_type=FILTER_TYPE,
        filter_value=FILTER_VALUE,
        paginate=False,
        for_date=target,
    )
    logger.info(f"API returned {len(results)} result(s).")
    for res in results:
        _process_single(res, check_updates=False, for_date=target)


def poll_updated_results():
    target = today()
    logger.info(f"--- Checking for updated results on {target} ---")
    results = fetch_latest_results(
        page_size=50,
        filter_type=FILTER_TYPE,
        filter_value=FILTER_VALUE,
        paginate=True,
        for_date=target,
    )
    logger.info(f"API returned {len(results)} result(s) for diff check.")
    for res in results:
        _process_single(res, check_updates=True, for_date=target)


# ═════════════════════════════════════════════════════════════════════════════
# ENTRY POINT
# ═════════════════════════════════════════════════════════════════════════════

def main():
    # ── Startup banner ────────────────────────────────────────────────────
    logger.info("=" * 56)
    logger.info("ET Screener Bot starting up")
    logger.info(f"  Poll interval A (new):     {POLL_INT_A}s")
    logger.info(f"  Poll interval B (updates): {POLL_INT_B}s")
    logger.info(f"  Records in DB:             {store.count()}")
    logger.info("=" * 56)

    # ── Telegram health check ─────────────────────────────────────────────
    if not BOT_TOKEN or not CHAT_ID:
        logger.warning("BOT_TOKEN or CHAT_ID not set — running in DB-only mode (no Telegram).")
    else:
        if sender and sender.test_connection():
            logger.info("Telegram connection OK.")
        else:
            logger.error("Telegram health check FAILED. Check BOT_TOKEN and CHAT_ID in .env")

    # ── Date prompt ───────────────────────────────────────────────────────
    start_date = _prompt_start_date()

    # ── Catchup mode (if start_date is before today) ──────────────────────
    if start_date < today():
        _catchup(start_date)

    # ── Live watch mode ───────────────────────────────────────────────────
    logger.info("Entering live watch mode...")

    scheduler = BackgroundScheduler(daemon=True)
    scheduler.add_job(poll_new_results,     "interval", seconds=POLL_INT_A, max_instances=1, id="poll_new")
    scheduler.add_job(poll_updated_results, "interval", seconds=POLL_INT_B, max_instances=1, id="poll_updates")
    scheduler.start()

    # Run once immediately so today's results appear right away
    poll_new_results()

    try:
        while True:
            time.sleep(1)
    except (KeyboardInterrupt, SystemExit):
        logger.info("Shutting down...")
        scheduler.shutdown(wait=False)
        if sender:
            sender.close()
        logger.info("Bot stopped.")


if __name__ == "__main__":
    main()