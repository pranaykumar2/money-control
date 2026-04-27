# MC Screener Bot — Telegram Earnings Alert Bot

A production-grade Python bot that polls the **MoneyControl Rapid Results API**
for newly declared quarterly earnings, renders a professional alert card image,
and delivers it to a Telegram channel in real-time.

---

## Features

- **Real-time polling** at configurable intervals for new and updated results
- **Professional card images** rendered via Pillow (Inter font, 2400px canvas)
- **SQLite persistence** with WAL mode for concurrent read/write safety
- **Circuit breaker** — pauses Telegram sends after repeated failures
- **Auto-purge** — daily cleanup of old records to keep the DB bounded
- **Graceful shutdown** — proper SIGTERM/SIGINT handling for Docker/systemd
- **Cross-platform** — works on Windows, macOS, Linux, and Android (Termux)

---

## Project Structure

```
mc-screener-bot/
├── main.py                   # Entry point, scheduler, signal handling
├── config.py                 # Centralised config validation (fail-fast)
├── healthcheck.py            # Pre-flight verification of all systems
├── api/
│   └── fetcher.py            # MoneyControl API client (persistent connection)
├── db/
│   └── store.py              # SQLite persistence (WAL mode, auto-purge)
├── renderer/
│   └── card.py               # Pillow card image generator
├── telegram/
│   └── sender.py             # Telegram Bot API (circuit breaker + throttle)
├── assets/                   # Inter font files
├── cache/                    # Generated card images (auto-created)
├── .env                      # Your configuration (not committed)
├── .env.example              # Config template
├── requirements.txt
└── README.md
```

---

## Quick Start

### 1. Clone the repository
```bash
git clone <repo-url>
cd mc-screener-bot
```

### 2. Create a virtual environment
```bash
python -m venv venv
source venv/bin/activate  # Linux/macOS
# or
.\venv\Scripts\activate   # Windows
```

### 3. Install dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure
```bash
cp .env.example .env
```
Edit `.env` and set your `BOT_TOKEN` and `CHAT_ID`.

### 5. Run the healthcheck
```bash
python healthcheck.py
```
This verifies the API, renders a sample card, and optionally sends it to
your Telegram channel.

### 6. Start the bot
```bash
python main.py
```

---

## Setup on Android (Termux)

1. Install **Termux** from [F-Droid](https://f-droid.org/packages/com.termux/)
   > Do NOT use the Play Store version — it is outdated.

2. Install system packages:
   ```bash
   pkg update && pkg upgrade
   pkg install python python-pip libjpeg-turbo freetype git
   ```

3. Clone and set up the project:
   ```bash
   git clone <repo-url>
   cd mc-screener-bot
   pip install -r requirements.txt
   cp .env.example .env
   nano .env  # Fill in BOT_TOKEN and CHAT_ID
   ```

4. Run:
   ```bash
   python healthcheck.py  # Verify first
   python main.py          # Start the bot
   ```

5. Keep running in background:
   ```bash
   termux-wake-lock
   nohup python main.py &
   ```

---

## Configuration Reference

| Key | Default | Description |
|---|---|---|
| `BOT_TOKEN` | *(required)* | Telegram bot token from @BotFather |
| `CHAT_ID` | *(required)* | Channel ID (e.g. `-1001234567890`) or username (`@channel`) |
| `POLL_INTERVAL_A` | `300` | Seconds between new-result checks (min: 30) |
| `POLL_INTERVAL_B` | `900` | Seconds between update-diff checks (min: 60) |
| `DB_PATH` | `results.db` | Path to the SQLite database file |
| `PURGE_DAYS` | `90` | Auto-delete records older than this many days (min: 7) |

---

## Notes

- **Fonts**: Inter font files should be placed in `assets/`. The healthcheck
  verifies they are present.
- **Logs**: Written to `bot.log` (rotating, max 5 MB × 2 files) and stdout.
- **Database**: Results are persisted in SQLite with WAL journal mode. Delete
  `results.db` to reset and re-send all current results.
- **Card cache**: Images in `cache/` can be safely deleted at any time.
- **Circuit breaker**: If Telegram is unreachable for 5 consecutive sends, the
  bot pauses delivery for 5 minutes then retries automatically.
