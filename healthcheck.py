"""
healthcheck.py — Run this before starting the bot to verify all systems are working.

Usage:
    python healthcheck.py

Checks:
    1. Font availability
    2. MoneyControl API reachability
    3. Card rendering (generates a sample card)
    4. Telegram bot token + chat ID validity (optional)
    5. Telegram photo send (optional)

NOTE: This script reads .env directly (not via config.py) so it can run
even when BOT_TOKEN/CHAT_ID are not yet configured.
"""

import os
import sys
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
CHAT_ID   = os.getenv("CHAT_ID", "").strip()

PASS = "\033[92m  PASS\033[0m"
FAIL = "\033[91m  FAIL\033[0m"
WARN = "\033[93m  WARN\033[0m"
SKIP = "\033[90m  SKIP\033[0m"


def check_fonts():
    print("\n[1] Font files")
    expected = ["Inter_18pt-Black.ttf", "Inter_18pt-Bold.ttf",
                "Inter_18pt-Regular.ttf", "Inter_18pt-SemiBold.ttf",
                "Inter_18pt-Medium.ttf"]
    found = 0
    for name in expected:
        p = os.path.join("assets", name)
        if os.path.exists(p):
            found += 1
    if found == len(expected):
        print(f"{PASS}  All {found} core Inter fonts found in assets/")
    elif found > 0:
        print(f"{WARN}  {found}/{len(expected)} core fonts found (some may be missing)")
    else:
        # Check for any Inter font at all
        all_fonts = [f for f in os.listdir("assets") if f.startswith("Inter") and f.endswith(".ttf")]
        if all_fonts:
            print(f"{PASS}  {len(all_fonts)} Inter font file(s) found in assets/")
        else:
            print(f"{FAIL}  No Inter fonts found in assets/")
            return False
    return True


def check_api():
    print("\n[2] MoneyControl Rapid Results API")
    import httpx

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://www.moneycontrol.com",
        "Referer": "https://www.moneycontrol.com/",
    }
    params = {
        "limit": 3,
        "page": 1,
        "type": "LR",
        "subType": "yoy",
    }
    try:
        with httpx.Client(timeout=10) as client:
            resp = client.get(
                "https://api.moneycontrol.com/mcapi/v1/earnings/rapid-results",
                headers=headers,
                params=params,
            )
            resp.raise_for_status()
            data = resp.json()

            if data.get("success") != 1:
                print(f"{FAIL}  API returned success={data.get('success')}")
                return False, None

            inner = data.get("data", {})
            results = inner.get("list", [])
            table_header = inner.get("tableHeader", [])
            print(f"{PASS}  API reachable. Got {len(results)} result(s).")
            if table_header:
                print(f"         Table header: {table_header}")
            if results and len(results[0]) > 1:
                sc_id = results[0][6] if len(results[0]) > 6 else "N/A"
                print(f"         First result: {results[0][1]} (scID: {sc_id})")

            # Normalise first result for card test
            sample = None
            if results:
                from api.fetcher import _normalize
                sample = _normalize(results[0], table_header)
            return True, sample
    except Exception as exc:
        print(f"{FAIL}  API error: {exc}")
        return False, None


def check_card(sample_data):
    print("\n[3] Card rendering")
    if sample_data is None:
        # Use a mock result if API returned nothing
        sample_data = {
            "stockName": "Healthcheck Test Company",
            "sectorName": "Technology",
            "seoString": "/technology/testcompany/TST",
            "financialType": "Consolidated",
            "exchange": "N",
            "ltp": "1,234.50",
            "changeP": "2.45",
            "scID": "TST",
            "declaredDate": "April 18, 2026",
            "tableHeader": ["Q4 FY25-26", "Mar 26", "Mar 25", "Growth"],
            "quarterData": [
                ["Revenue", "1,234", "987", "25"],
                ["Gross Profit", "456", "321", "42"],
                ["Net Profit", "234", "120", "-5.3"],
            ],
        }
        print(f"{WARN}  No live API data; using mock data for render test.")

    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from renderer.card import generate_result_card
        os.makedirs("cache", exist_ok=True)
        path = generate_result_card(
            sample_data, is_update=False, output_path="cache/healthcheck_card.jpg",
        )
        size = os.path.getsize(path)
        print(f"{PASS}  Card rendered: {path} ({size:,} bytes)")
        return path
    except Exception as exc:
        print(f"{FAIL}  Card rendering failed: {exc}")
        import traceback
        traceback.print_exc()
        return None


def check_telegram(card_path):
    print("\n[4] Telegram connectivity")
    if not BOT_TOKEN:
        print(f"{SKIP}  BOT_TOKEN not set in .env")
        return False
    if not CHAT_ID:
        print(f"{SKIP}  CHAT_ID not set in .env")
        return False

    import httpx
    try:
        with httpx.Client(timeout=10) as client:
            resp = client.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getMe")
            data = resp.json()
            if data.get("ok"):
                bot = data["result"]
                print(f"{PASS}  Bot valid: @{bot.get('username')} ({bot.get('first_name')})")
            else:
                print(f"{FAIL}  getMe failed: {data}")
                return False

        # Optionally send the sample card
        if card_path and os.path.exists(card_path):
            print("         Sending sample card to your channel...")
            with open(card_path, "rb") as f:
                resp2 = httpx.post(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
                    data={
                        "chat_id": CHAT_ID,
                        "caption": "<b>Healthcheck OK</b> — MC Screener Bot is ready.",
                        "parse_mode": "HTML",
                    },
                    files={"photo": ("healthcheck.jpg", f, "image/jpeg")},
                    timeout=20,
                )
            d2 = resp2.json()
            if d2.get("ok"):
                print(f"{PASS}  Sample card sent to channel successfully.")
            else:
                print(f"{FAIL}  Send failed: {d2}")
                return False
        return True
    except Exception as exc:
        print(f"{FAIL}  Telegram error: {exc}")
        return False


def check_db():
    print("\n[5] Database")
    try:
        from db.store import Store
        db_path = os.getenv("DB_PATH", "results.db")
        s = Store(db_path)
        rows = s.count()
        print(f"{PASS}  Database OK: {db_path} ({rows} records)")
        return True
    except Exception as exc:
        print(f"{FAIL}  Database error: {exc}")
        return False


if __name__ == "__main__":
    print("=" * 52)
    print("  MC Screener Bot — Health Check")
    print("=" * 52)

    check_fonts()
    api_ok, sample = check_api()
    card_path = check_card(sample)
    check_db()
    tg_ok = check_telegram(card_path)

    print("\n" + "=" * 52)
    if api_ok and card_path:
        print("  Result: Core systems OK. Bot is ready to run.")
        if not tg_ok:
            print("  Note:   Set BOT_TOKEN + CHAT_ID in .env for Telegram delivery.")
    else:
        print("  Result: One or more checks failed. See above.")
    print("=" * 52 + "\n")
