"""
healthcheck.py — Run this before starting the bot to verify all systems are working.

Usage:
    python healthcheck.py

Checks:
    1. Font download / availability
    2. ET Screener API reachability
    3. Telegram bot token + chat ID validity
    4. Card rendering (generates a sample card)
    5. Telegram photo send (optional)
"""

import os
import sys
import json
import urllib.request
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
CHAT_ID   = os.getenv("CHAT_ID", "")

PASS = "\033[92m  PASS\033[0m"
FAIL = "\033[91m  FAIL\033[0m"
WARN = "\033[93m  WARN\033[0m"
SKIP = "\033[90m  SKIP\033[0m"


def check_fonts():
    print("\n[1] Font files")
    font_paths = ["assets/Inter-Regular.ttf", "assets/Inter-Bold.ttf"]
    all_ok = True
    for p in font_paths:
        if os.path.exists(p):
            size = os.path.getsize(p)
            print(f"{PASS}  {p} ({size:,} bytes)")
        else:
            print(f"{WARN}  {p} not found — will be downloaded at runtime")
            all_ok = False
    return all_ok


def check_api():
    print("\n[2] ET Screener API")
    import datetime
    import httpx

    now = datetime.datetime.now()
    midnight = datetime.datetime(now.year, now.month, now.day, 0, 0, 0)
    epoch_ms = int(midnight.timestamp() * 1000)

    payload = {
        "date": epoch_ms,
        "filterType": "index",
        "filterValue": [],
        "apiType": "latest-results",
        "pageSize": 1,
        "pageNo": 1,
    }
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Content-Type": "application/json",
        "Origin": "https://economictimes.indiatimes.com",
        "Referer": "https://economictimes.indiatimes.com/",
    }
    try:
        with httpx.Client(timeout=10) as client:
            resp = client.post(
                "https://etapi.indiatimes.com/et-screener/declared-companies",
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            companies = data.get("declaredCompanies", [])
            total     = data.get("pageSummary", {}).get("totalRecords", 0)
            print(f"{PASS}  API reachable. Total records today: {total}")
            if companies:
                print(f"         First result: {companies[0].get('assetName')} ({companies[0].get('quarterName')})")
            return True, companies[0] if companies else None
    except Exception as exc:
        print(f"{FAIL}  API error: {exc}")
        return False, None


def check_card(sample_data: dict | None):
    print("\n[3] Card rendering")
    if sample_data is None:
        # Use a mock result if API returned nothing
        sample_data = {
            "assetId": "TEST",
            "assetName": "Healthcheck Test Company",
            "sectorName": "Technology",
            "resultType": "Standalone",
            "quarterName": "Q4-FY26",
            "activeQuarterName": "Mar 26",
            "previousQuarterName": "Mar 25",
            "salesData": {"activeQuarter": 1234.56, "previousQuarter": 987.65, "growth": 25.0},
            "netProfitData": {"activeQuarter": 234.56, "previousQuarter": 120.0, "growth": -5.3},
            "marketCap": 45000.0,
            "pe": 22.5,
            "eps": 15.4,
        }
        print(f"{WARN}  No live API data; using mock data for render test.")

    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from renderer.card import generate_result_card
        os.makedirs("cache", exist_ok=True)
        path = generate_result_card(sample_data, is_update=False, output_path="cache/healthcheck_card.jpg")
        size = os.path.getsize(path)
        print(f"{PASS}  Card rendered: {path} ({size:,} bytes)")
        return path
    except Exception as exc:
        print(f"{FAIL}  Card rendering failed: {exc}")
        return None


def check_telegram(card_path: str | None):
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
                    data={"chat_id": CHAT_ID, "caption": "<b>Healthcheck OK</b> — ET Screener Bot is ready.", "parse_mode": "HTML"},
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


if __name__ == "__main__":
    print("=" * 52)
    print("  ET Screener Bot — Health Check")
    print("=" * 52)

    check_fonts()
    api_ok, sample = check_api()
    card_path = check_card(sample)
    tg_ok = check_telegram(card_path)

    print("\n" + "=" * 52)
    if api_ok and card_path:
        print("  Result: Core systems OK. Bot is ready to run.")
        if not tg_ok:
            print("  Note:   Set BOT_TOKEN + CHAT_ID in .env for Telegram delivery.")
    else:
        print("  Result: One or more checks failed. See above.")
    print("=" * 52 + "\n")
