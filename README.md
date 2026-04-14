# ET Screener Results — Telegram Alert Bot

A cross-platform automated Python bot that polls the Economic Times Screener API
for newly declared quarterly results, renders a professional alert card, and
delivers it to a Telegram channel.

---

## Requirements

- Works on **Windows, macOS, Linux** and **Android via Termux**
- Python 3.10+

---

## Project Structure

```
et-screener-bot/
├── main.py                   # Entry point and scheduler
├── healthcheck.py            # Run before starting to verify all systems
├── api/
│   └── fetcher.py            # ET Screener API polling + pagination + retry
├── db/
│   └── store.py              # SQLite persistence (thread-safe)
├── renderer/
│   └── card.py               # Pillow card image generator
├── telegram/
│   └── sender.py             # Telegram Bot API delivery
├── assets/                   # Auto-populated with font files on first run
├── cache/                    # Generated card images (auto-created)
├── .env.example              # Config template
├── requirements.txt
└── README.md
```

---

## Setup on PC (Windows / Linux / macOS)

**1. Clone or download the repository:**
```bash
git clone <repo-url>
cd et-screener-bot
```

**2. Install dependencies:**
```bash
pip install -r requirements.txt
```

**3. Configure your environment:**
```bash
cp .env.example .env
```
Edit `.env` and set your `BOT_TOKEN` and `CHAT_ID`.

**4. Run the healthcheck first:**
```bash
python healthcheck.py
```
This verifies the API is reachable, renders a sample card, and optionally
sends it to your Telegram channel so you can confirm everything looks right
before starting the bot.

**5. Start the bot:**
```bash
python main.py
```

---

## Setup on Android (Termux)

**1. Install Termux** from [F-Droid](https://f-droid.org/packages/com.termux/).
   > Do NOT use the Play Store version — it is outdated and unsupported.

**2. Update packages and install dependencies:**
```bash
pkg update && pkg upgrade
pkg install python python-pip libjpeg-turbo freetype nano git
```

**3. Clone or copy the project into Termux:**
```bash
# Option A: clone from git
git clone <repo-url>
cd et-screener-bot

# Option B: if files are in your phone storage
termux-setup-storage
cp -r /sdcard/et-screener-bot ~/et-screener-bot
cd ~/et-screener-bot
```

**4. Install Python packages:**
```bash
pip install -r requirements.txt
```

**5. Configure:**
```bash
cp .env.example .env
nano .env   # Fill in BOT_TOKEN and CHAT_ID, then Ctrl+X to save
```

**6. Run the healthcheck:**
```bash
python healthcheck.py
```

**7. Start the bot:**
```bash
python main.py
```

**8. (Optional) Keep it running in the background:**
```bash
# Prevent Termux from being killed when the screen turns off
termux-wake-lock

# Run in background with nohup
nohup python main.py &

# Or use a Termux session — swipe right in the app for session management
```

---

## Configuration Reference

| Key | Default | Description |
|---|---|---|
| `BOT_TOKEN` | *(required)* | Telegram bot token from @BotFather |
| `CHAT_ID` | *(required)* | Channel username (`@channel`) or numeric group ID |
| `POLL_INTERVAL_A` | `300` | Seconds between new-result checks |
| `POLL_INTERVAL_B` | `900` | Seconds between update-diff checks |
| `FILTER_TYPE` | `index` | ET Screener API filter type |
| `FILTER_VALUE` | `[]` | JSON array of filter values (`[]` = all results) |

---

## Notes

- Fonts (Inter) are downloaded automatically on first run into `assets/`.
  If the download fails (e.g. no internet), a bitmap fallback font is used.
- Logs are written to `bot.log` (rotating, max 5 MB × 2 files).
- Results are persisted in `results.db` (SQLite). Delete this file to reset
  the bot's memory and re-send all current results.
- Card images are cached in `cache/`. You can safely delete this folder at
  any time — cards are regenerated as needed.
