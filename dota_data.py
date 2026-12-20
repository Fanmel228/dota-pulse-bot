import html
import json
import random
import re
import uuid
from pathlib import Path
from typing import Optional

import aiohttp
import feedparser

from config import CACHE_DIR, DATA_DIR, MEDIA_DIR

STATE_FILE = DATA_DIR / "state.json"

HERO_CROP_URL = "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/heroes/crops/{short_name}.png"
OPENDOTA_HERO_STATS = "https://api.opendota.com/api/heroStats"
STEAM_DOTA_NEWS = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid=570&count=12&maxlength=500"

RSS_FEEDS = [
    "https://www.cybersport.ru/rss/dota-2",
    "https://dota2.ru/rss/news/",
]

# Открытые Telegram-каналы с Dota 2 мемами (проверенные живые каналы, парсится t.me/s/<username>)
MEME_TG_CHANNELS = [
    "dota_2_mem",
    "roflodota",
    "dota_memy2",
]

# Публичный Meme API по сабреддитам Dota 2 (работает стабильно с облачных серверов)
MEME_API_URLS = [
    "https://meme-api.com/gimme/dota2memes/10",
    "https://meme-api.com/gimme/DotA2/10",
]

# Уточнённые роли популярных героев (полностью на русском)
ROLE_OVERRIDES = {
    "abaddon": "ОФФЛЕЙН / САППОРТ",
    "visage": "МИД / ОФФЛЕЙН",
    "vengefulspirit": "САППОРТ  •  ПОЗ. 4 / 5",
    "omniknight": "САППОРТ / ОФФЛЕЙН",
    "skeleton_king": "КЕРРИ  •  ПОЗ. 1",
    "wraith_king": "КЕРРИ  •  ПОЗ. 1",
    "lycan": "ОФФЛЕЙН / МИД",
    "necrolyte": "МИД / ОФФЛЕЙН",
    "underlord": "ОФФЛЕЙН  •  ПОЗ. 3",
    "centaur": "ОФФЛЕЙН  •  ПОЗ. 3",
    "axe": "ОФФЛЕЙН  •  ПОЗ. 3",
    "mars": "ОФФЛЕЙН  •  ПОЗ. 3",
    "legion_commander": "ОФФЛЕЙН  •  ПОЗ. 3",
    "bristleback": "ОФФЛЕЙН  •  ПОЗ. 3",
    "tidehunter": "ОФФЛЕЙН  •  ПОЗ. 3",
    "primal_beast": "МИД / ОФФЛЕЙН",
    "silencer": "САППОРТ  •  ПОЗ. 4 / 5",
    "witch_doctor": "САППОРТ  •  ПОЗ. 4 / 5",
    "warlock": "САППОРТ  •  ПОЗ. 5",
    "jakiro": "САППОРТ  •  ПОЗ. 4 / 5",
    "crystal_maiden": "САППОРТ  •  ПОЗ. 5",
    "lich": "САППОРТ  •  ПОЗ. 5",
    "lion": "САППОРТ  •  ПОЗ. 4 / 5",
    "ogre_magi": "САППОРТ  •  ПОЗ. 4 / 5",
    "pudge": "РОУМ / ОФФЛЕЙН",
    "riki": "МИД / КЕРРИ",
    "meepo": "МИД / КЕРРИ",
    "huskar": "МИД  •  ПОЗ. 2",
    "zeus": "МИД / САППОРТ",
    "invoker": "МИД  •  ПОЗ. 2",
    "storm_spirit": "МИД  •  ПОЗ. 2",
    "ember_spirit": "МИД  •  ПОЗ. 2",
    "void_spirit": "МИД  •  ПОЗ. 2",
    "queenofpain": "МИД  •  ПОЗ. 2",
    "puck": "МИД  •  ПОЗ. 2",
}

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
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            data.setdefault("seen_news", [])
            data.setdefault("seen_memes", [])
            data.setdefault("used_polls", [])
            return data
        except Exception:
            pass
    return {"seen_news": [], "seen_memes": [], "used_polls": []}


def _save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _clean_html(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    # Убираем любые чужие @теги и ссылки t.me
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"@\w+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _is_mostly_english(text: str) -> bool:
    if not text:
        return False
    latin = len(re.findall(r"[A-Za-z]", text))
    cyrillic = len(re.findall(r"[А-Яа-яЁё]", text))
    return latin > 12 and latin > cyrillic * 1.3


async def translate_to_ru(text: str) -> str:
    """Переводит англоязычный текст на русский (имена героев и игровые термины остаются естественными)."""
    if not text or not _is_mostly_english(text):
        return text
    try:
        params = {
            "client": "gtx",
            "sl": "auto",
            "tl": "ru",
            "dt": "t",
            "q": text[:900],
        }
        async with aiohttp.ClientSession(headers={"User-Agent": "Mozilla/5.0"}) as session:
            async with session.get(
                "https://translate.googleapis.com/translate_a/single",
                params=params,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status == 200:
                    data = await resp.json(content_type=None)
                    translated = "".join(part[0] for part in data[0] if part and part[0])
                    return translated.strip() or text
    except Exception:
        pass
    return text


async def download_file(url: str, dest: Path, headers: Optional[dict] = None) -> Optional[Path]:
    if not url or not url.startswith("http"):
        return None
    req_headers = {"User-Agent": "Mozilla/5.0 (compatible; DotaPulseBot/2.0)"}
    if headers:
        req_headers.update(headers)
    try:
        async with aiohttp.ClientSession(headers=req_headers) as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=18)) as resp:
                if resp.status == 200:
                    data = await resp.read()
                    if len(data) > 2500:
                        dest.write_bytes(data)
                        return dest
    except Exception:
        return None
    return None


async def download_hero_crop(short_name: str) -> Optional[Path]:
    """Скачивает и кэширует официальный арт героя с CDN Dota 2."""
    target = CACHE_DIR / f"{short_name}.png"
    if target.exists() and target.stat().st_size > 5000:
        return target
    url = HERO_CROP_URL.format(short_name=short_name)
    return await download_file(url, target)


async def fetch_top_meta_heroes(limit: int = 3) -> list[dict]:
    """
    Берёт реальную статистику героев из OpenDota API (ранги Legend–Immortal)
    и возвращает топ-3 героев по винрейту с официальными артами.
    """
    async with aiohttp.ClientSession() as session:
        async with session.get(OPENDOTA_HERO_STATS, timeout=aiohttp.ClientTimeout(total=20)) as resp:
            resp.raise_for_status()
            raw_heroes = await resp.json()

    scored = []
    for h in raw_heroes:
        picks = sum(int(h.get(f"{b}_pick", 0) or 0) for b in (5, 6, 7, 8))
        wins = sum(int(h.get(f"{b}_win", 0) or 0) for b in (5, 6, 7, 8))
        if picks < 2500:
            continue

        wr = (wins / picks) * 100.0
        short_name = (h.get("name") or "").replace("npc_dota_hero_", "")
        roles = h.get("roles") or []
        if short_name in ROLE_OVERRIDES:
            role_ru = ROLE_OVERRIDES[short_name]
        elif "Carry" in roles:
            role_ru = "КЕРРИ  •  ПОЗ. 1"
        elif "Support" in roles:
            role_ru = "САППОРТ  •  ПОЗ. 4 / 5"
        elif "Durable" in roles or "Initiator" in roles:
            role_ru = "ОФФЛЕЙН  •  ПОЗ. 3"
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
    pool = scored[:10]
    selected = pool[:limit]
    if len(pool) >= limit + 2:
        selected = sorted(random.sample(pool[:8], limit), key=lambda x: x["winrate"], reverse=True)

    for hero in selected:
        hero["image_path"] = await download_hero_crop(hero["short_name"])

    return selected


def _extract_rss_image(entry) -> Optional[str]:
    """Пытается вытащить реальную картинку новости из RSS-элемента."""
    for enc in entry.get("enclosures", []) or []:
        href = enc.get("href") or enc.get("url")
        if href and any(ext in href.lower() for ext in (".jpg", ".jpeg", ".png", ".webp", "image")):
            return href
    for media in entry.get("media_content", []) or []:
        url = media.get("url")
        if url:
            return url
    for media in entry.get("media_thumbnail", []) or []:
        url = media.get("url")
        if url:
            return url
    summary_raw = entry.get("summary", "") or ""
    m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', summary_raw)
    if m:
        return m.group(1)
    return None


async def _fetch_og_image(session: aiohttp.ClientSession, page_url: str) -> Optional[str]:
    """Вытягивает og:image со страницы новости, если в RSS не было картинки."""
    if not page_url or not page_url.startswith("http"):
        return None
    try:
        async with session.get(page_url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
            if resp.status != 200:
                return None
            chunk = await resp.text(errors="ignore")
            m = re.search(
                r'<meta[^>]+(?:property|name)=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
                chunk[:25000],
                re.IGNORECASE,
            )
            if not m:
                m = re.search(
                    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']og:image["\']',
                    chunk[:25000],
                    re.IGNORECASE,
                )
            if m:
                return html.unescape(m.group(1))
    except Exception:
        return None
    return None


async def fetch_fresh_news() -> Optional[dict]:
    """Ищет свежую неопубликованную новость по Dota 2 и скачивает её реальную картинку."""
    state = _load_state()
    seen = set(state.get("seen_news", []))

    headers = {"User-Agent": "Mozilla/5.0 (compatible; DotaPulseBot/2.0)"}
    async with aiohttp.ClientSession(headers=headers) as session:
        # 1. Русскоязычные киберспортивные RSS
        for feed_url in RSS_FEEDS:
            try:
                async with session.get(feed_url, timeout=aiohttp.ClientTimeout(total=12)) as resp:
                    if resp.status != 200:
                        continue
                    xml_text = await resp.text()
                parsed = feedparser.parse(xml_text)
                for entry in parsed.entries[:12]:
                    link = entry.get("link") or entry.get("id") or ""
                    title = _clean_html(entry.get("title", ""))
                    summary = _clean_html(entry.get("summary", ""))
                    if not title or link in seen:
                        continue

                    img_url = _extract_rss_image(entry) or await _fetch_og_image(session, link)
                    img_path = None
                    if img_url:
                        img_path = await download_file(img_url, MEDIA_DIR / f"news_{uuid.uuid4().hex[:8]}.jpg")

                    title_ru = await translate_to_ru(title)
                    summary_ru = await translate_to_ru(summary[:320] + ("..." if len(summary) > 320 else ""))

                    seen.add(link)
                    state["seen_news"] = list(seen)[-120:]
                    _save_state(state)
                    return {
                        "title": title_ru,
                        "summary": summary_ru,
                        "link": link,
                        "source": "Киберспорт Dota 2",
                        "image_path": img_path,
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
                        link = item.get("url", "")
                        img_url = await _fetch_og_image(session, link)
                        img_path = None
                        if img_url:
                            img_path = await download_file(img_url, MEDIA_DIR / f"news_{uuid.uuid4().hex[:8]}.jpg")

                        raw_title = _clean_html(item.get("title", ""))
                        raw_summary = _clean_html(item.get("contents", ""))[:320]
                        title_ru = await translate_to_ru(raw_title)
                        summary_ru = await translate_to_ru(raw_summary)

                        seen.add(gid)
                        state["seen_news"] = list(seen)[-120:]
                        _save_state(state)
                        return {
                            "title": title_ru,
                            "summary": summary_ru,
                            "link": link,
                            "source": "Новости Dota 2",
                            "image_path": img_path,
                        }
        except Exception:
            pass

    return None


async def fetch_fresh_meme() -> Optional[dict]:
    """
    Ищет свежий мем по Dota 2 (картинку) из:
    1) открытых Telegram-каналов с Dota-мемами (t.me/s/<channel>)
    2) Reddit (r/dota2memes, r/DotA2 Fluff)
    Возвращает dict: {image_path, caption_hint, source}.
    """
    state = _load_state()
    seen = set(state.get("seen_memes", []))

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}
    candidates = []

    async with aiohttp.ClientSession(headers=headers) as session:
        # 1. Публичные Telegram-каналы с мемами
        tg_channels = list(MEME_TG_CHANNELS)
        random.shuffle(tg_channels)
        for ch in tg_channels:
            try:
                async with session.get(f"https://t.me/s/{ch}", timeout=aiohttp.ClientTimeout(total=12)) as resp:
                    if resp.status != 200:
                        continue
                    page = await resp.text()
                # Ищем блоки сообщений с фото
                blocks = re.findall(
                    r'data-post="([^"]+)"(.*?)tgme_widget_message_footer',
                    page,
                    re.DOTALL,
                )
                for post_id, block in reversed(blocks[-15:]):
                    if post_id in seen:
                        continue
                    img_match = re.search(
                        r"tgme_widget_message_photo_wrap[^>]+background-image:url\('([^']+)'\)",
                        block,
                    )
                    if not img_match:
                        continue
                    txt_match = re.search(
                        r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
                        block,
                        re.DOTALL,
                    )
                    caption_hint = _clean_html(txt_match.group(1)) if txt_match else ""
                    # Пропускаем рекламу и посты со ссылками в самом тексте
                    if re.search(r"t\.me/|@\w+|erid|реклам|промокод|ставк|фрибет|подпис", caption_hint, re.IGNORECASE):
                        continue
                    if len(caption_hint) > 180:
                        caption_hint = ""
                    candidates.append(
                        {
                            "id": post_id,
                            "url": img_match.group(1),
                            "caption_hint": caption_hint,
                            "source": f"TG @{ch}",
                        }
                    )
            except Exception:
                continue
            if len(candidates) >= 8:
                break

        # 2. Фолбэк — Meme API (r/dota2memes и r/DotA2)
        if not candidates:
            for api_url in MEME_API_URLS:
                try:
                    async with session.get(api_url, timeout=aiohttp.ClientTimeout(total=12)) as resp:
                        if resp.status != 200:
                            continue
                        data = await resp.json()
                    for item in data.get("memes", []):
                        pid = f"memeapi:{item.get('postLink', '')}"
                        url = item.get("url", "")
                        if not url or pid in seen or item.get("nsfw"):
                            continue
                        if not any(url.lower().endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".webp")):
                            continue
                        candidates.append(
                            {
                                "id": pid,
                                "url": url,
                                "caption_hint": (item.get("title") or "")[:140],
                                "source": f"Reddit r/{item.get('subreddit', 'DotA2')}",
                            }
                        )
                except Exception:
                    continue

    random.shuffle(candidates)
    for item in candidates:
        out = MEDIA_DIR / f"meme_{uuid.uuid4().hex[:8]}.jpg"
        saved = await download_file(item["url"], out)
        if saved:
            seen.add(item["id"])
            state["seen_memes"] = list(seen)[-200:]
            _save_state(state)
            caption_ru = await translate_to_ru(item["caption_hint"])
            return {
                "image_path": saved,
                "caption_hint": caption_ru,
            }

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
