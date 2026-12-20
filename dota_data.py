import json
import random
import re
from pathlib import Path
from typing import Optional

import aiohttp
import feedparser

from config import CACHE_DIR, DATA_DIR

STATE_FILE = DATA_DIR / "state.json"

HERO_CROP_URL = "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/heroes/crops/{short_name}.png"
OPENDOTA_HERO_STATS = "https://api.opendota.com/api/heroStats"
STEAM_DOTA_NEWS = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid=570&count=10&maxlength=500"

RSS_FEEDS = [
    "https://www.cybersport.ru/rss/dota-2",
    "https://dota2.ru/rss/news/",
]

POLL_POOL = [
    {
        "question": "🎯 На каком рейтинге сейчас играешь в Dota 2?",
        "options": [
            "Рекрут — Страж (до 1500 MMR)",
            "Рыцарь — Герой (1500 – 3000 MMR)",
            "Легенда — Властелин (3000 – 4600 MMR)",
            "Божество — Титан (4600+ MMR)",
            "Играю только Turbo / All Pick",
            "Уже не играю, просто смотрю киберспорт 👀",
        ],
    },
    {
        "question": "⚔️ Какая позиция сейчас самая сложная для апа ММР в соло?",
        "options": [
            "Керри (Pos 1)",
            "Мидер (Pos 2)",
            "Оффлейнер (Pos 3)",
            "Четвёрка (Pos 4)",
            "Пятёрка (Pos 5)",
        ],
    },
    {
        "question": "🔥 За кого больше всего бесит играть на линии в этом патче?",
        "options": [
            "За пассивного саппорта, который стоит за спиной",
            "За керри, который не умеет добивать крипов",
            "За мидера, который не даёт СС и не приходит на ганг",
            "За лесника с первой минуты",
            "Я сам(а) причина тильта команды 😎",
        ],
    },
    {
        "question": "🏆 Какой формат турниров по Dota 2 тебе нравится больше?",
        "options": [
            "Классический The International со стадионом",
            "Крупные LAN-ивенты (ESL / DreamLeague / EWC)",
            "Быстрые онлайн-турниры с плотным расписанием",
            "Смотрю только хайлайты и финалы",
        ],
    },
    {
        "question": "⏱ Сколько каток в день обычно играешь?",
        "options": [
            "1–2 катки после работы / учёбы",
            "3–5 каток — стабильный гринд",
            "6+ каток, пока не апну +100 MMR",
            "Играю только по выходным с пати",
            "Захожу только на ивенты и патчи",
        ],
    },
]


def _load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"seen_news": [], "used_polls": []}


def _save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _clean_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text


async def download_hero_crop(short_name: str) -> Optional[Path]:
    """Скачивает и кэширует официальный арт героя с CDN Dota 2."""
    target = CACHE_DIR / f"{short_name}.png"
    if target.exists() and target.stat().st_size > 5000:
        return target

    url = HERO_CROP_URL.format(short_name=short_name)
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                if resp.status == 200:
                    data = await resp.read()
                    target.write_bytes(data)
                    return target
    except Exception:
        return None
    return None


async def fetch_top_meta_heroes(limit: int = 3) -> list[dict]:
    """
    Берёт реальную статистику героев из OpenDota API (высокие ранги / паблики)
    и возвращает топ-3 героев по винрейту с официальными артами.
    """
    async with aiohttp.ClientSession() as session:
        async with session.get(OPENDOTA_HERO_STATS, timeout=aiohttp.ClientTimeout(total=20)) as resp:
            resp.raise_for_status()
            raw_heroes = await resp.json()

    scored = []
    for h in raw_heroes:
        # Считаем суммарный пикрейт и винрейт на рангах Legend–Immortal (5–8)
        picks = sum(int(h.get(f"{b}_pick", 0) or 0) for b in (5, 6, 7, 8))
        wins = sum(int(h.get(f"{b}_win", 0) or 0) for b in (5, 6, 7, 8))
        if picks < 2500:
            continue

        wr = (wins / picks) * 100.0
        short_name = (h.get("name") or "").replace("npc_dota_hero_", "")
        roles = h.get("roles") or []
        if "Carry" in roles:
            role_ru = "КЕРРИ  •  POS 1"
        elif "Support" in roles:
            role_ru = "САППОРТ  •  POS 4 / 5"
        elif "Durable" in roles or "Initiator" in roles:
            role_ru = "ОФФЛЕЙН  •  POS 3"
        else:
            role_ru = "КОР  •  МИД / ФЛЕКС"

        scored.append(
            {
                "localized_name": h.get("localized_name", short_name.title()),
                "short_name": short_name,
                "winrate": round(wr, 1),
                "picks": picks,
                "role_ru": role_ru,
                "primary_attr": h.get("primary_attr", "all"),
            }
        )

    scored.sort(key=lambda x: x["winrate"], reverse=True)
    # Берём из топ-10 с небольшим разнообразием, чтобы не слать один и тот же топ каждый день
    pool = scored[:10]
    selected = pool[:limit]
    if len(pool) >= limit + 2:
        selected = sorted(random.sample(pool[:8], limit), key=lambda x: x["winrate"], reverse=True)

    for hero in selected:
        hero["image_path"] = await download_hero_crop(hero["short_name"])

    return selected


async def fetch_fresh_news() -> Optional[dict]:
    """Ищет свежую неопубликованную новость по Dota 2 из RSS или Steam News API."""
    state = _load_state()
    seen = set(state.get("seen_news", []))

    async with aiohttp.ClientSession(headers={"User-Agent": "DotaPulseBot/1.0"}) as session:
        # 1. Пробуем русскоязычные киберспортивные RSS
        for feed_url in RSS_FEEDS:
            try:
                async with session.get(feed_url, timeout=aiohttp.ClientTimeout(total=12)) as resp:
                    if resp.status != 200:
                        continue
                    xml_text = await resp.text()
                parsed = feedparser.parse(xml_text)
                for entry in parsed.entries[:10]:
                    link = entry.get("link") or entry.get("id") or ""
                    title = _clean_html(entry.get("title", ""))
                    summary = _clean_html(entry.get("summary", ""))
                    if not title or link in seen:
                        continue

                    seen.add(link)
                    state["seen_news"] = list(seen)[-100:]
                    _save_state(state)
                    return {
                        "title": title,
                        "summary": summary[:320] + ("..." if len(summary) > 320 else ""),
                        "link": link,
                        "source": "Киберспорт Dota 2",
                    }
            except Exception:
                continue

        # 2. Фолбэк — официальные новости Dota 2 из Steam API
        try:
            async with session.get(STEAM_DOTA_NEWS, timeout=aiohttp.ClientTimeout(total=12)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    items = data.get("appnews", {}).get("newsitems", [])
                    for item in items:
                        gid = str(item.get("gid", ""))
                        if not gid or gid in seen:
                            continue
                        seen.add(gid)
                        state["seen_news"] = list(seen)[-100:]
                        _save_state(state)
                        return {
                            "title": _clean_html(item.get("title", "")),
                            "summary": _clean_html(item.get("contents", ""))[:320],
                            "link": item.get("url", ""),
                            "source": "Steam / Dota 2",
                        }
        except Exception:
            pass

    return None


def get_next_poll() -> dict:
    """Выбирает следующий опрос из пула без повторов подряд."""
    state = _load_state()
    used = state.get("used_polls", [])
    available = [i for i in range(len(POLL_POOL)) if i not in used]
    if not available:
        used = []
        available = list(range(len(POLL_POOL)))
    idx = random.choice(available)
    used.append(idx)
    state["used_polls"] = used
    _save_state(state)
    return POLL_POOL[idx]
