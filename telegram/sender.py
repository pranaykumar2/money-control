import os
import httpx
import logging
import time
from typing import Optional

logger = logging.getLogger(__name__)


class TelegramSender:
    def __init__(self, token: str, chat_id: str):
        self.token   = token
        self.chat_id = chat_id
        self._base   = f"https://api.telegram.org/bot{token}"
        self._client = httpx.Client(timeout=30.0)

    # ── Internal helpers ──────────────────────────────────────────────────

    def _post(self, endpoint: str, **kwargs) -> Optional[dict]:
        """POST to a Telegram API endpoint with up to 3 attempts and rate-limit backoff."""
        url = f"{self._base}/{endpoint}"

        for attempt in range(3):
            try:
                resp = self._client.post(url, **kwargs)
                data = resp.json()

                if data.get("ok"):
                    return data

                # Telegram rate limit
                if resp.status_code == 429:
                    wait = data.get("parameters", {}).get("retry_after", 5)
                    logger.warning(f"Telegram rate-limited. Waiting {wait}s...")
                    time.sleep(wait)
                    continue

                logger.error(f"Telegram API error [{endpoint}]: {data}")
                return None

            except httpx.TimeoutException:
                logger.warning(f"Telegram request timed out (attempt {attempt + 1}/3)")
            except httpx.RequestError as exc:
                logger.error(f"Network error sending to Telegram: {exc}")

            if attempt < 2:
                time.sleep(2 ** attempt)

        return None

    # ── Public methods ────────────────────────────────────────────────────

    def send_photo(self, photo_path: str, caption: str = "") -> bool:
        """Send a JPEG card image with no caption (image speaks for itself).
        Falls back to a plain text message if the file is missing."""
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
        self._client.close()