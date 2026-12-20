import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = DATA_DIR / "hero_cache"
DATA_DIR.mkdir(exist_ok=True)
CACHE_DIR.mkdir(exist_ok=True)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0").strip() or "0")
CHANNEL_ID = os.getenv("CHANNEL_ID", "@dotapulse_news").strip()
TIMEZONE = os.getenv("TIMEZONE", "Europe/Moscow").strip()

# Расписание отправки черновиков в личку (часы по TIMEZONE)
NEWS_HOUR = 11
META_HOUR = 16
POLL_HOUR = 20
