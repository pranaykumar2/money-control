import httpx
import logging
import time
import datetime
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

API_URL = "https://etapi.indiatimes.com/et-screener/declared-companies"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Content-Type": "application/json",
    "Origin": "https://economictimes.indiatimes.com",
    "Referer": "https://economictimes.indiatimes.com/"
}

# ET Screener API always expects midnight IST (UTC+5:30), regardless of
# where the bot is running. Using local midnight would produce the wrong
# epoch on any machine outside India and return 0 results for valid days.
_IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def date_to_epoch_ms(d: datetime.date) -> int:
    """
    Convert a date to epoch milliseconds at midnight IST (UTC+5:30).

    Verified against browser payload:
        07-Apr-2026 midnight IST -> 1775500200000  (matches browser exactly)
    """
    midnight_ist = datetime.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=_IST)
    return int(midnight_ist.timestamp() * 1000)


def today() -> datetime.date:
    """Return today's date in IST."""
    return datetime.datetime.now(_IST).date()


def fetch_latest_results(
    page_size: int = 10,
    max_retries: int = 3,
    filter_type: str = "index",
    filter_value: list = None,
    paginate: bool = False,
    for_date: Optional[datetime.date] = None,
) -> List[Dict[str, Any]]:
    """
    Polls the ET Screener API for declared quarterly results on a specific date.

    Args:
        page_size:    Number of records per page.
        max_retries:  Max retry attempts on network failure.
        filter_type:  API filter type (e.g. "index").
        filter_value: List of filter values (e.g. [] for all).
        paginate:     If True, fetches ALL pages automatically.
        for_date:     The date to fetch results for. Defaults to today (IST).

    Returns:
        List of result dicts from the API.
    """
    if filter_value is None:
        filter_value = []
    if for_date is None:
        for_date = today()

    epoch_ms = date_to_epoch_ms(for_date)
    all_results: List[Dict[str, Any]] = []
    page = 1

    while True:
        payload = {
            "date": epoch_ms,
            "filterType": filter_type,
            "filterValue": filter_value,
            "apiType": "latest-results",
            "pageSize": page_size,
            "pageNo": page,
        }

        data = _fetch_page(payload, max_retries)
        if data is None:
            logger.error(f"Failed to fetch page {page} for {for_date}. Aborting.")
            break

        companies = data.get("declaredCompanies", [])
        all_results.extend(companies)

        if not paginate:
            break

        summary = data.get("pageSummary", {})
        total_records = summary.get("totalRecords", 0)
        logger.info(f"  Page {page}: {len(companies)} results (total declared: {total_records})")

        if len(all_results) >= total_records or not companies:
            break

        page += 1

    return all_results


def _fetch_page(payload: dict, max_retries: int) -> Optional[Dict[str, Any]]:
    """Fetches a single page from the API with retry + exponential backoff."""
    for attempt in range(max_retries):
        try:
            with httpx.Client(timeout=15.0) as client:
                response = client.post(API_URL, headers=HEADERS, json=payload)
                response.raise_for_status()
                return response.json()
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