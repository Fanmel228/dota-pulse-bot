import asyncio
import html
import json
import random
import re
import uuid
from pathlib import Path
from typing import Optional

import aiohttp
import feedparser

from config import CACHE_DIR, DATA_DIR, ITEM_CACHE_DIR, MEDIA_DIR

STATE_FILE = DATA_DIR / "state.json"
ITEMS_CONST_FILE = DATA_DIR / "items_const_v2.json"

HERO_CROP_URL = "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/heroes/crops/{short_name}.png"
ITEM_ICON_URL = "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/items/{item_key}.png"
OPENDOTA_HERO_STATS = "https://api.opendota.com/api/heroStats"
OPENDOTA_HERO_ITEMS = "https://api.opendota.com/api/heroes/{hero_id}/itemPopularity"
OPENDOTA_ITEMS_CONST = "https://api.opendota.com/api/constants/items"
OPENDOTA_PRO_MATCHES = "https://api.opendota.com/api/proMatches"
STEAM_DOTA_NEWS = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid=570&count=12&maxlength=500"
STEAM_DOTA_PATCHES = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid=570&count=5&maxlength=600&feeds=steam_community_announcements"

RSS_FEEDS = [
    "https://www.cybersport.ru/rss/dota-2",
    "https://dota2.ru/rss/news/",
]

# Проверенные живые Telegram-каналы с Dota 2 мемами
MEME_TG_CHANNELS = [
    "dota_2_mem",
    "roflodota",
    "dota_memy2",
]

# Фолбэк — стабильный Meme API по сабреддитам Dota 2
MEME_API_URLS = [
    "https://meme-api.com/gimme/dota2memes/10",
    "https://meme-api.com/gimme/DotA2/10",
]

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
    "batrider": "ОФФЛЕЙН / МИД",
    "chen": "САППОРТ  •  ПОЗ. 5",
    "io": "САППОРТ  •  ПОЗ. 5",
    "oracle": "САППОРТ  •  ПОЗ. 5",
    "earth_spirit": "РОУМ / МИД",
    "morphling": "КЕРРИ  •  ПОЗ. 1",
    "lone_druid": "МИД / КЕРРИ",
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
            "Керри (Поз. 1)",
            "Мидер (Поз. 2)",
            "Оффлейнер (Поз. 3)",
            "Четвёрка (Поз. 4)",
            "Пятёрка (Поз. 5)",
        ],
    },
    {
        "question": "🔥 Что больше всего бесит в пабликах в этом патче?",
        "options": [
            "Пассивный саппорт, который стоит за спиной",
            "Керри, который не умеет добивать крипов",
            "Мидер без СС и без гангов",
            "Лесник с первой минуты",
            "Я сам(а) причина тильта команды 😎",
        ],
    },
    {
        "question": "🏆 Какой формат турниров по Dota 2 нравится больше?",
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

QUIZ_POOL = [
    {
        "question": "🧠 Викторина: какой герой может переродиться после смерти без Aegis благодаря ультимейту?",
        "options": ["Abaddon", "Wraith King", "Undying", "Pugna"],
        "correct_option_id": 1,
        "explanation": "Ультимейт Reincarnation у Wraith King воскрешает его на том же месте и замедляет врагов вокруг!",
    },
    {
        "question": "🧠 Викторина: какой предмет полностью снимает большинство негативных эффектов и даёт неуязвимость к дебаффам?",
        "options": ["Manta Style", "Linken's Sphere", "Black King Bar", "Lotus Orb"],
        "correct_option_id": 2,
        "explanation": "Black King Bar (BKB) — главный предмет для защиты от контроля и магического урона в драке.",
    },
    {
        "question": "🧠 Викторина: у какого героя ультимейт позволяет украсть последнюю применённую способность врага?",
        "options": ["Morphling", "Rubick", "Silencer", "Oracle"],
        "correct_option_id": 1,
        "explanation": "Spell Steal у Rubick крадёт последний использованный скилл вражеского героя.",
    },
    {
        "question": "🧠 Викторина: на какой минуте в обычном матче Dota 2 впервые появляется Руна Мудрости?",
        "options": ["На 5-й минуте", "На 7-й минуте", "На 10-й минуте", "На 3-й минуте"],
        "correct_option_id": 1,
        "explanation": "Руна Мудрости (Wisdom Rune) появляется каждые 7 минут — на 7:00, 14:00, 21:00 и далее.",
    },
    {
        "question": "🧠 Викторина: какой предмет собирается из Demon Edge и Sacred Relic?",
        "options": ["Daedalus", "Divine Rapier", "Monkey King Bar", "Abyssal Blade"],
        "correct_option_id": 1,
        "explanation": "Divine Rapier (350 урона) собирается из Sacred Relic + Demon Edge и выпадает при смерти!",
    },
    {
        "question": "🧠 Викторина: кто из героев может утащить врага на лассо через всю драку?",
        "options": ["Pudge", "Batrider", "Magnus", "Clockwerk"],
        "correct_option_id": 1,
        "explanation": "Flaming Lasso у Batrider связывает врага и позволяет утащить его прямо в свою команду.",
    },
    {
        "question": "🧠 Викторина: сколько длится Aegis of the Immortal в инвентаре до исчезновения?",
        "options": ["3 минуты", "4 минуты", "5 минут", "6 минут"],
        "correct_option_id": 2,
        "explanation": "Aegis действует ровно 5 минут, после чего исчезает и полностью восстанавливает здоровье и ману владельцу.",
    },
    {
        "question": "🧠 Викторина: какая команда первой в истории выиграла The International два раза подряд?",
        "options": ["Team Spirit", "OG", "Team Liquid", "Natus Vincere"],
        "correct_option_id": 1,
        "explanation": "OG стали двукратными чемпионами подряд на TI8 (2018) и TI9 (2019).",
    },
]

# Предметы без компонентов, которые всё равно считаются готовыми (например, Blink Dagger)
ALLOWED_STANDALONE_ITEMS = {
    "blink",
    "ghost",
    "gem",
}

# Дешёвые/расходные или промежуточные предметы, которые не показываем в финальном билде
SKIP_BUILD_ITEMS = {
    "tango", "flask", "clarity", "enchanted_mango", "branches", "faerie_fire",
    "ward_observer", "ward_sentry", "ward_dispenser", "smoke_of_deceit", "dust",
    "tpscroll", "magic_stick", "magic_wand", "quelling_blade", "circlet",
    "slippers", "mantle", "gauntlets", "wind_lace", "boots", "infused_raindrop",
    "blood_grenade", "aghanims_shard", "bracer", "wraith_band", "null_talisman",
    "soul_ring", "orb_of_corrosion", "urn_of_shadows", "falcon_blade",
    "helm_of_iron_will", "ring_of_basilius", "buckler", "headdress",
}


def _load_state() -> dict:
    if STATE_FILE.exists():
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            data.setdefault("seen_news", [])
            data.setdefault("seen_memes", [])
            data.setdefault("seen_clips", [])
            data.setdefault("seen_patches", [])
            data.setdefault("used_polls", [])
            data.setdefault("used_quizzes", [])
            return data
        except Exception:
            pass
    return {
        "seen_news": [],
        "seen_memes": [],
        "seen_clips": [],
        "seen_patches": [],
        "used_polls": [],
        "used_quizzes": [],
    }


def _save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _clean_html(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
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
    """Переводит англоязычный текст на русский, сохраняя имена героев и термины."""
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
    req_headers = {"User-Agent": "Mozilla/5.0 (compatible; DotaPulseBot/3.0)"}
    if headers:
        req_headers.update(headers)
    try:
        async with aiohttp.ClientSession(headers=req_headers) as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=18)) as resp:
                if resp.status == 200:
                    data = await resp.read()
                    if len(data) > 1000:
                        dest.write_bytes(data)
                        return dest
    except Exception:
        return None
    return None


async def download_hero_crop(short_name: str) -> Optional[Path]:
    target = CACHE_DIR / f"{short_name}.png"
    if target.exists() and target.stat().st_size > 5000:
        return target
    url = HERO_CROP_URL.format(short_name=short_name)
    return await download_file(url, target)


async def download_item_icon(item_key: str) -> Optional[Path]:
    target = ITEM_CACHE_DIR / f"{item_key}.png"
    if target.exists() and target.stat().st_size > 500:
        return target
    url = ITEM_ICON_URL.format(item_key=item_key)
    return await download_file(url, target)


async def _fetch_all_scored_heroes() -> list[dict]:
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
                "id": h.get("id"),
                "localized_name": h.get("localized_name", short_name.title()),
                "short_name": short_name,
                "winrate": round(wr, 1),
                "picks": picks,
                "role_ru": role_ru,
            }
        )
    return scored


async def fetch_top_meta_heroes(limit: int = 3) -> list[dict]:
    scored = await _fetch_all_scored_heroes()
    scored.sort(key=lambda x: x["winrate"], reverse=True)
    pool = scored[:10]
    selected = pool[:limit]
    if len(pool) >= limit + 2:
        selected = sorted(random.sample(pool[:8], limit), key=lambda x: x["winrate"], reverse=True)
    for hero in selected:
        hero["image_path"] = await download_hero_crop(hero["short_name"])
    return selected


async def fetch_antimeta_heroes(limit: int = 3) -> list[dict]:
    """Возвращает 3 героев с самым низким винрейтом на рангах Легенда–Титан."""
    scored = await _fetch_all_scored_heroes()
    scored.sort(key=lambda x: x["winrate"])
    pool = scored[:10]
    selected = pool[:limit]
    if len(pool) >= limit + 2:
        selected = sorted(random.sample(pool[:8], limit), key=lambda x: x["winrate"])
    for hero in selected:
        hero["image_path"] = await download_hero_crop(hero["short_name"])
    return selected


async def _get_items_id_map() -> dict[str, dict]:
    """Кэширует словарь item_id -> {key, dname, cost, is_finished} из OpenDota."""
    if ITEMS_CONST_FILE.exists() and ITEMS_CONST_FILE.stat().st_size > 5000:
        try:
            return json.loads(ITEMS_CONST_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    async with aiohttp.ClientSession() as session:
        async with session.get(OPENDOTA_ITEMS_CONST, timeout=aiohttp.ClientTimeout(total=20)) as resp:
            resp.raise_for_status()
            raw = await resp.json()
    id_map = {}
    for key, info in raw.items():
        iid = info.get("id")
        if iid is None:
            continue
        cost = int(info.get("cost") or 0)
        components = info.get("components")
        # Конечный собранный предмет: имеет компоненты и стоит >= 1500 золота, либо Blink/Ghost
        is_finished = (bool(components) and cost >= 1500) or (key in ALLOWED_STANDALONE_ITEMS)
        id_map[str(iid)] = {
            "key": key,
            "dname": info.get("dname") or key.replace("_", " ").title(),
            "cost": cost,
            "is_finished": is_finished,
        }
    ITEMS_CONST_FILE.write_text(json.dumps(id_map, ensure_ascii=False), encoding="utf-8")
    return id_map


async def fetch_hero_of_the_day() -> Optional[dict]:
    """Выбирает сильного метового героя и загружает его популярные предметы с официальными иконками."""
    scored = await _fetch_all_scored_heroes()
    scored.sort(key=lambda x: x["winrate"], reverse=True)
    if not scored:
        return None
    hero = random.choice(scored[:14])
    hero["image_path"] = await download_hero_crop(hero["short_name"])

    id_map = await _get_items_id_map()
    items_result = []
    try:
        async with aiohttp.ClientSession() as session:
            url = OPENDOTA_HERO_ITEMS.format(hero_id=hero["id"])
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                if resp.status == 200:
                    pop = await resp.json()
                    combined: dict[str, int] = {}
                    for stage in ("mid_game_items", "late_game_items"):
                        for iid, cnt in (pop.get(stage) or {}).items():
                            combined[str(iid)] = combined.get(str(iid), 0) + int(cnt)
                    sorted_ids = sorted(combined.items(), key=lambda kv: kv[1], reverse=True)
                    for iid, _ in sorted_ids:
                        meta = id_map.get(iid)
                        if not meta:
                            continue
                        key = meta["key"]
                        if (
                            not meta.get("is_finished")
                            or key in SKIP_BUILD_ITEMS
                            or key.startswith("recipe_")
                        ):
                            continue
                        icon_path = await download_item_icon(key)
                        if icon_path:
                            items_result.append({"key": key, "dname": meta["dname"], "icon_path": icon_path})
                        if len(items_result) >= 6:
                            break
    except Exception:
        pass

    hero["items"] = items_result
    return hero


async def fetch_pro_matches(limit: int = 4) -> list[dict]:
    """Загружает последние завершённые матчи про-сцены из OpenDota."""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(OPENDOTA_PRO_MATCHES, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                if resp.status != 200:
                    return []
                raw = await resp.json()
        matches = []
        for m in raw:
            r_name = (m.get("radiant_name") or "").strip()
            d_name = (m.get("dire_name") or "").strip()
            league = (m.get("league_name") or "").strip()
            if not r_name or not d_name or not league:
                continue
            r_score = m.get("radiant_score", 0)
            d_score = m.get("dire_score", 0)
            winner = r_name if m.get("radiant_win") else d_name
            dur_min = int((m.get("duration") or 0) // 60)
            matches.append(
                {
                    "radiant": r_name,
                    "dire": d_name,
                    "radiant_score": r_score,
                    "dire_score": d_score,
                    "winner": winner,
                    "league": league,
                    "duration_min": dur_min,
                }
            )
            if len(matches) >= limit:
                break
        return matches
    except Exception:
        return []


async def check_new_valve_patch(seed_only: bool = False) -> Optional[dict]:
    """Проверяет официальные анонсы / патчи Valve Dota 2. При seed_only запоминает текущие без алерта."""
    state = _load_state()
    seen = set(state.get("seen_patches", []))
    try:
        async with aiohttp.ClientSession(headers={"User-Agent": "Mozilla/5.0"}) as session:
            async with session.get(STEAM_DOTA_PATCHES, timeout=aiohttp.ClientTimeout(total=12)) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json()
            items = data.get("appnews", {}).get("newsitems", [])
            if seed_only or not seen:
                for it in items:
                    gid = str(it.get("gid", ""))
                    if gid:
                        seen.add(gid)
                state["seen_patches"] = list(seen)[-50:]
                _save_state(state)
                return None

            for it in items:
                gid = str(it.get("gid", ""))
                if not gid or gid in seen:
                    continue
                seen.add(gid)
                state["seen_patches"] = list(seen)[-50:]
                _save_state(state)

                raw_title = _clean_html(it.get("title", ""))
                raw_body = _clean_html(it.get("contents", ""))[:360]
                title_ru = await translate_to_ru(raw_title)
                body_ru = await translate_to_ru(raw_body)
                return {
                    "title": title_ru,
                    "summary": body_ru,
                    "link": it.get("url", ""),
                }
    except Exception:
        return None
    return None


def _extract_rss_image(entry) -> Optional[str]:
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
    state = _load_state()
    seen = set(state.get("seen_news", []))

    headers = {"User-Agent": "Mozilla/5.0 (compatible; DotaPulseBot/3.0)"}
    async with aiohttp.ClientSession(headers=headers) as session:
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
                        "image_path": img_path,
                    }
            except Exception:
                continue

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
                            "image_path": img_path,
                        }
        except Exception:
            pass

    return None


async def fetch_fresh_meme() -> Optional[dict]:
    state = _load_state()
    seen = set(state.get("seen_memes", []))

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}
    candidates = []

    async with aiohttp.ClientSession(headers=headers) as session:
        tg_channels = list(MEME_TG_CHANNELS)
        random.shuffle(tg_channels)
        for ch in tg_channels:
            try:
                async with session.get(f"https://t.me/s/{ch}", timeout=aiohttp.ClientTimeout(total=12)) as resp:
                    if resp.status != 200:
                        continue
                    page = await resp.text()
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
                    if re.search(r"t\.me/|@\w+|erid|реклам|промокод|ставк|фрибет|подпис", caption_hint, re.IGNORECASE):
                        continue
                    if len(caption_hint) > 180:
                        caption_hint = ""
                    candidates.append(
                        {
                            "id": post_id,
                            "url": img_match.group(1),
                            "caption_hint": caption_hint,
                        }
                    )
            except Exception:
                continue
            if len(candidates) >= 8:
                break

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


async def find_match_highlight_url(team_a: str, team_b: str) -> Optional[str]:
    """Ищет ссылку на хайлайты / нарезку конкретного матча на YouTube."""
    query = f"Dota 2 {team_a} vs {team_b} highlights"
    try:
        async with aiohttp.ClientSession(
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}
        ) as session:
            async with session.get(
                "https://www.youtube.com/results",
                params={"search_query": query},
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status != 200:
                    return None
                body = await resp.text(errors="ignore")
            m = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', body)
            if m:
                return f"https://youtu.be/{m.group(1)}"
    except Exception:
        return None
    return None


async def download_youtube_thumb(video_url: str) -> Optional[Path]:
    """Скачивает реальную обложку YouTube-хайлайта (i.ytimg.com не блокируется с серверов)."""
    if not video_url:
        return None
    m = re.search(r"(?:youtu\.be/|v=)([A-Za-z0-9_-]{11})", video_url)
    if not m:
        return None
    vid = m.group(1)
    for quality in ("maxresdefault", "sddefault", "hqdefault"):
        url = f"https://i.ytimg.com/vi/{vid}/{quality}.jpg"
        out = MEDIA_DIR / f"yt_thumb_{vid}.jpg"
        saved = await download_file(url, out)
        if saved and saved.stat().st_size > 15_000:
            return saved
    return None


async def cut_youtube_highlight(video_url: str, start_sec: int = 35, duration_sec: int = 25) -> Optional[Path]:
    """
    Скачивает и вырезает динамичный 25-сек отрывок хайлайта с YouTube через yt-dlp + ffmpeg.
    При любой блокировке YouTube тихо возвращает None (бот переключится на карточку-фото).
    """
    if not video_url:
        return None
    out_path = MEDIA_DIR / f"hl_{uuid.uuid4().hex[:8]}.mp4"
    end_sec = start_sec + duration_sec
    section = f"*{start_sec}-{end_sec}"

    cmd = [
        "yt-dlp",
        "--no-playlist",
        "--quiet",
        "--no-warnings",
        "--extractor-args", "youtube:player_client=android,tv_embedded",
        "-f", "best[height<=720][ext=mp4]/bestvideo[height<=720]+bestaudio/best[height<=720]",
        "--merge-output-format", "mp4",
        "--download-sections", section,
        "--force-keyframes-at-cuts",
        "--max-filesize", "25M",
        "-o", str(out_path),
        video_url,
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await asyncio.wait_for(proc.communicate(), timeout=50)
        if out_path.exists() and 40_000 < out_path.stat().st_size <= 30 * 1024 * 1024:
            return out_path
    except Exception:
        pass

    # Чистим временные/недокачанные файлы
    for p in MEDIA_DIR.glob(f"{out_path.stem}*"):
        try:
            p.unlink()
        except Exception:
            pass
    return None


async def fetch_fresh_clip() -> Optional[dict]:
    """
    Ищет короткий смешной клип / нарезку (MP4) по Dota 2 в открытых Telegram-каналах.
    """
    state = _load_state()
    seen = set(state.get("seen_clips", []))

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}
    candidates = []

    async with aiohttp.ClientSession(headers=headers) as session:
        tg_channels = list(MEME_TG_CHANNELS)
        random.shuffle(tg_channels)
        for ch in tg_channels:
            try:
                async with session.get(f"https://t.me/s/{ch}", timeout=aiohttp.ClientTimeout(total=12)) as resp:
                    if resp.status != 200:
                        continue
                    page = await resp.text()
                blocks = re.findall(
                    r'data-post="([^"]+)"(.*?)tgme_widget_message_footer',
                    page,
                    re.DOTALL,
                )
                for post_id, block in reversed(blocks[-18:]):
                    if post_id in seen:
                        continue
                    vid_match = re.search(r'<video[^>]+src="([^"]+)"', block)
                    if not vid_match:
                        continue
                    txt_match = re.search(
                        r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
                        block,
                        re.DOTALL,
                    )
                    caption_hint = _clean_html(txt_match.group(1)) if txt_match else ""
                    if re.search(r"t\.me/|@\w+|erid|реклам|промокод|ставк|фрибет|подпис", caption_hint, re.IGNORECASE):
                        continue
                    if len(caption_hint) > 180:
                        caption_hint = ""
                    candidates.append(
                        {
                            "id": post_id,
                            "url": html.unescape(vid_match.group(1)),
                            "caption_hint": caption_hint,
                        }
                    )
            except Exception:
                continue
            if len(candidates) >= 6:
                break

    random.shuffle(candidates)
    for item in candidates:
        out = MEDIA_DIR / f"clip_{uuid.uuid4().hex[:8]}.mp4"
        try:
            async with aiohttp.ClientSession(headers=headers) as session:
                async with session.get(item["url"], timeout=aiohttp.ClientTimeout(total=25)) as resp:
                    if resp.status != 200:
                        continue
                    cl = int(resp.headers.get("Content-Length", "0") or "0")
                    if cl > 28 * 1024 * 1024:
                        continue
                    data = await resp.read()
                    if 20_000 < len(data) <= 28 * 1024 * 1024:
                        out.write_bytes(data)
                        seen.add(item["id"])
                        state["seen_clips"] = list(seen)[-200:]
                        _save_state(state)
                        caption_ru = await translate_to_ru(item["caption_hint"])
                        return {
                            "video_path": out,
                            "caption_hint": caption_ru,
                        }
        except Exception:
            continue

    return None


def get_next_poll() -> dict:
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


def get_next_quiz() -> dict:
    state = _load_state()
    used = state.get("used_quizzes", [])
    available = [i for i in range(len(QUIZ_POOL)) if i not in used]
    if not available:
        used = []
        available = list(range(len(QUIZ_POOL)))
    idx = random.choice(available)
    used.append(idx)
    state["used_quizzes"] = used
    _save_state(state)
    return QUIZ_POOL[idx]
