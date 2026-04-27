"""
telegram/sender.py — Telegram Bot API delivery with production safeguards.

Features:
  - Persistent httpx.Client for connection reuse
  - Retry with exponential backoff + rate-limit awareness (429)
  - Circuit breaker: after N consecutive failures, pause outbound sends
    for a cooldown period to avoid log flooding during Telegram outages
  - Send throttle: minimum gap between sends to respect Telegram limits
"""

import os
import time
import httpx
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# Circuit breaker settings
_CB_THRESHOLD = 5       # consecutive failures before tripping
_CB_COOLDOWN  = 300     # seconds to pause after tripping (5 min)

# Throttle: minimum seconds between any two sends
_THROTTLE_GAP = 1.0


class TelegramSender:
    def __init__(self, token: str, chat_id: str):
        self.token   = token
        self.chat_id = chat_id
        self._base   = f"https://api.telegram.org/bot{token}"
        self._client = httpx.Client(timeout=30.0)

        # Circuit breaker state
        self._consecutive_fails = 0
        self._circuit_open_until: float = 0.0

        # Throttle state
        self._last_send_ts: float = 0.0

    # ── Internal helpers ──────────────────────────────────────────────────

    def _is_circuit_open(self) -> bool:
        """Check if the circuit breaker is tripped."""
        if self._consecutive_fails < _CB_THRESHOLD:
            return False
        if time.time() < self._circuit_open_until:
            return True
        # Cooldown expired — half-open: allow a probe
        return False

    def _record_success(self):
        self._consecutive_fails = 0

    def _record_failure(self):
        self._consecutive_fails += 1
        if self._consecutive_fails >= _CB_THRESHOLD:
            self._circuit_open_until = time.time() + _CB_COOLDOWN
            logger.warning(
                f"Circuit breaker OPEN — {self._consecutive_fails} consecutive "
                f"failures. Pausing sends for {_CB_COOLDOWN}s."
            )

    def _throttle(self):
        """Enforce minimum gap between sends."""
        elapsed = time.time() - self._last_send_ts
        if elapsed < _THROTTLE_GAP:
            time.sleep(_THROTTLE_GAP - elapsed)
        self._last_send_ts = time.time()

    def _post(self, endpoint: str, **kwargs) -> Optional[dict]:
        """POST to a Telegram API endpoint with retry, rate-limit, and circuit breaker."""
        if self._is_circuit_open():
            remaining = int(self._circuit_open_until - time.time())
            logger.warning(f"Circuit breaker open — skipping send ({remaining}s remaining)")
            return None

        self._throttle()
        url = f"{self._base}/{endpoint}"

        for attempt in range(3):
            try:
                resp = self._client.post(url, **kwargs)
                data = resp.json()

                if data.get("ok"):
                    self._record_success()
                    return data

                # Telegram rate limit
                if resp.status_code == 429:
                    wait = data.get("parameters", {}).get("retry_after", 5)
                    logger.warning(f"Telegram rate-limited. Waiting {wait}s...")
                    time.sleep(wait)
                    continue

                logger.error(f"Telegram API error [{endpoint}]: {data}")
                self._record_failure()
                return None

            except httpx.TimeoutException:
                logger.warning(f"Telegram request timed out (attempt {attempt + 1}/3)")
            except httpx.RequestError as exc:
                logger.error(f"Network error sending to Telegram: {exc}")

            self._record_failure()

            if attempt < 2:
                time.sleep(2 ** attempt)

        return None

    # ── Public methods ────────────────────────────────────────────────────

    def send_photo(self, photo_path: str, caption: str = "") -> bool:
        """Send a JPEG card image. Falls back to text if file is missing."""
        if not os.path.exists(photo_path):
            logger.warning(f"Photo not found: {photo_path}. Sending text fallback.")
            return self.send_message(caption or "[Image unavailable]")

        try:
            with open(photo_path, "rb") as f:
                result = self._post(
                    "sendPhoto",
                    data={"chat_id": self.chat_id},
                    files={"photo": ("card.jpg", f, "image/jpeg")},
                )
            return bool(result)
        except OSError as exc:
            logger.error(f"Could not read photo file: {exc}")
            return self.send_message(caption or "[Image read error]")

    def send_message(self, text: str) -> bool:
        """Send a plain HTML text message."""
        result = self._post(
            "sendMessage",
            json={"chat_id": self.chat_id, "text": text, "parse_mode": "HTML"},
        )
        return bool(result)

    def test_connection(self) -> bool:
        """Verify bot token is valid via getMe."""
        try:
            resp = self._client.get(f"{self._base}/getMe", timeout=10)
            data = resp.json()
            if data.get("ok"):
                bot_name = data["result"].get("username", "unknown")
                logger.info(f"Telegram connection OK. Bot: @{bot_name}")
                return True
            logger.error(f"getMe failed: {data}")
            return False
        except Exception as exc:
            logger.error(f"Telegram connection test failed: {exc}")
            return False

    def close(self):
        """Shut down the HTTP client cleanly."""
        self._client.close()