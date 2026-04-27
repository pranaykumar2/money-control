"""
api/fetcher.py — MoneyControl Rapid Results API client.

Uses a persistent httpx.Client for connection reuse (TCP+TLS handshake
is amortised across all requests).
"""

import httpx
import logging
import time
import datetime
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

API_URL = "https://api.moneycontrol.com/mcapi/v1/earnings/rapid-results"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://www.moneycontrol.com",
    "Referer": "https://www.moneycontrol.com/",
}

# IST timezone — used for today() helper
_IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def close():
    """No-op — clients are short-lived (one per request) to avoid CDN blocks."""
    pass


def today() -> datetime.date:
    """Return today's date in IST."""
    return datetime.datetime.now(_IST).date()


def _extract_sector(seo_string: str) -> str:
    """
    Extract a human-readable sector name from the seoString path.
    e.g. "/banks-private-sector/hdfcbank/HDF01" → "Banks Private Sector"
    """
    if not seo_string or not seo_string.startswith("/"):
        return ""
    parts = seo_string.strip("/").split("/")
    if not parts:
        return ""
    raw = parts[0]
    return raw.replace("-", " ").title()


def _normalize(raw_item: list, table_header: list) -> Dict[str, Any]:
    """
    Convert a positional array from the MC API into a named dict
    for downstream compatibility.

    Raw array positions:
      0: date           → "April 18, 2026"
      1: stockName      → "HDFC Bank"
      2: seoString      → "/banks-private-sector/hdfcbank/HDF01"
      3: ltp            → "799.90"
      4: changeP        → "0.56"
      5: quarterData    → [["Revenue","87,183","86,779","0.47"], ...]
      6: scID           → "HDF01"
      7: exchange        → "N" / "B"
      8: financialType  → "Consolidated" / "Standalone"
    """
    quarter_data = raw_item[5] if len(raw_item) > 5 else []
    seo_string = raw_item[2] if len(raw_item) > 2 else ""

    return {
        "declaredDate": raw_item[0] if len(raw_item) > 0 else "",
        "stockName":    raw_item[1] if len(raw_item) > 1 else "Unknown",
        "seoString":    seo_string,
        "sectorName":   _extract_sector(seo_string),
        "ltp":          raw_item[3] if len(raw_item) > 3 else "",
        "changeP":      raw_item[4] if len(raw_item) > 4 else "",
        "quarterData":  quarter_data,
        "scID":         raw_item[6] if len(raw_item) > 6 else "",
        "exchange":     raw_item[7] if len(raw_item) > 7 else "",
        "financialType": raw_item[8] if len(raw_item) > 8 else "",
        "tableHeader":  table_header,
    }


def fetch_latest_results(
    limit: int = 9,
    max_retries: int = 3,
    paginate: bool = False,
) -> List[Dict[str, Any]]:
    """
    Polls the MoneyControl Rapid Results API for declared quarterly results.

    Args:
        limit:        Number of records per page.
        max_retries:  Max retry attempts on network failure.
        paginate:     If True, fetches ALL pages automatically.

    Returns:
        List of normalised result dicts.
    """
    all_results: List[Dict[str, Any]] = []
    page = 1
    table_header: list = []

    while True:
        params = {
            "limit": limit,
            "page": page,
            "type": "LR",
            "subType": "yoy",
        }

        data = _fetch_page(params, max_retries)
        if data is None:
            logger.error(f"Failed to fetch page {page}. Aborting.")
            break

        inner = data.get("data", {})

        # Capture table header once (e.g. ["Q4 FY25-26", "Mar 26", "Mar 25", "Growth"])
        if not table_header:
            table_header = inner.get("tableHeader", [])

        raw_list = inner.get("list", [])

        if not raw_list:
            if page == 1:
                logger.info("API returned 0 results.")
            break

        for raw_item in raw_list:
            all_results.append(_normalize(raw_item, table_header))

        logger.info(f"  Page {page}: {len(raw_list)} results fetched (cumulative: {len(all_results)})")

        if not paginate:
            break

        # If fewer results than the limit, we've reached the last page
        if len(raw_list) < limit:
            break

        page += 1

    return all_results


def _fetch_page(params: dict, max_retries: int) -> Optional[Dict[str, Any]]:
    """Fetches a single page from the API with retry + exponential backoff.

    Uses a fresh httpx.Client per attempt — Akamai CDN blocks long-lived
    persistent connections as bot traffic, causing 403s.
    """
    for attempt in range(max_retries):
        try:
            with httpx.Client(timeout=15.0, follow_redirects=True) as client:
                response = client.get(API_URL, headers=HEADERS, params=params)
                response.raise_for_status()
                result = response.json()
                if result.get("success") != 1:
                    logger.warning(f"API returned success={result.get('success')} (attempt {attempt + 1})")
                return result
        except httpx.RequestError as exc:
            logger.error(f"Network error (attempt {attempt + 1}/{max_retries}): {exc}")
        except httpx.HTTPStatusError as exc:
            logger.error(f"HTTP {exc.response.status_code} error (attempt {attempt + 1}/{max_retries}): {exc}")
        except Exception as exc:
            logger.error(f"Unexpected error (attempt {attempt + 1}/{max_retries}): {exc}")

        if attempt < max_retries - 1:
            wait = 2 ** attempt
            logger.info(f"Retrying in {wait}s...")
            time.sleep(wait)

    return None