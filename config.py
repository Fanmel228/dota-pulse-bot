import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = DATA_DIR / "hero_cache"
ITEM_CACHE_DIR = DATA_DIR / "item_cache"
MEDIA_DIR = DATA_DIR / "media"
DATA_DIR.mkdir(exist_ok=True)
CACHE_DIR.mkdir(exist_ok=True)
ITEM_CACHE_DIR.mkdir(exist_ok=True)
MEDIA_DIR.mkdir(exist_ok=True)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0").strip() or "0")
CHANNEL_ID = os.getenv("CHANNEL_ID", "@dotapulse_news").strip()
CHANNEL_SLUG = CHANNEL_ID.lstrip("@")
CHANNEL_URL = f"https://t.me/{CHANNEL_SLUG}"
CHANNEL_SIGNATURE = f'<a href="{CHANNEL_URL}">⚡ Dota Pulse</a>'
TIMEZONE = os.getenv("TIMEZONE", "Europe/Moscow").strip()

# Расписание отправки черновиков в личку (часы по TIMEZONE)
NEWS_HOUR = 11
META_HOUR = 15
MEME_HOUR = 18
POLL_HOUR = 20
PATCH_CHECK_MINUTES = 60
