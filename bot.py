import asyncio
import html
import json
import logging
import uuid
from pathlib import Path
from typing import Optional

import pytz
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    BotCommand,
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from card_maker import build_hero_day_card, build_meta_card, build_news_card
from config import (
    ADMIN_ID,
    BOT_TOKEN,
    CHANNEL_ID,
    CHANNEL_SIGNATURE,
    CHANNEL_URL,
    DATA_DIR,
    MEDIA_DIR,
    MEME_HOUR,
    META_HOUR,
    NEWS_HOUR,
    PATCH_CHECK_MINUTES,
    POLL_HOUR,
    TIMEZONE,
)
from dota_data import (
    check_new_valve_patch,
    cut_youtube_highlight,
    fetch_antimeta_heroes,
    fetch_fresh_clip,
    fetch_fresh_meme,
    fetch_fresh_news,
    fetch_hero_of_the_day,
    fetch_pro_matches,
    fetch_top_meta_heroes,
    find_match_highlight_url,
    get_next_poll,
    get_next_quiz,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("dota-pulse-bot")

DRAFTS_FILE = DATA_DIR / "pending_drafts.json"

dp = Dispatcher()
EDITING_DRAFT: dict[int, str] = {}


def _load_drafts() -> dict:
    if DRAFTS_FILE.exists():
        try:
            return json.loads(DRAFTS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save_drafts(drafts: dict) -> None:
    DRAFTS_FILE.write_text(json.dumps(drafts, ensure_ascii=False, indent=2), encoding="utf-8")


MENU_BUTTONS = {
    "🔥 Новость": "news",
    "😂 Мем": "meme",
    "📈 Мета Топ-3": "meta",
    "📉 Анти-мета": "antimeta",
    "⚔️ Герой дня": "hero",
    "🏆 Матчи": "matches",
    "🎯 Опрос": "poll",
    "🧠 Викторина": "quiz",
    "📊 Статус": "status",
}


def _main_menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🔥 Новость"), KeyboardButton(text="😂 Мем")],
            [KeyboardButton(text="📈 Мета Топ-3"), KeyboardButton(text="📉 Анти-мета")],
            [KeyboardButton(text="⚔️ Герой дня"), KeyboardButton(text="🏆 Матчи")],
            [KeyboardButton(text="🎯 Опрос"), KeyboardButton(text="🧠 Викторина")],
            [KeyboardButton(text="📊 Статус")],
        ],
        resize_keyboard=True,
        input_field_placeholder="Выберите рубрику или скиньте свой пост...",
    )


def _start_inline_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔥 Свежая новость", callback_data="menu:news"),
                InlineKeyboardButton(text="😂 Найти мем", callback_data="menu:meme"),
            ],
            [
                InlineKeyboardButton(text="📈 Мета Топ-3", callback_data="menu:meta"),
                InlineKeyboardButton(text="📉 Анти-мета", callback_data="menu:antimeta"),
            ],
            [
                InlineKeyboardButton(text="⚔️ Герой дня", callback_data="menu:hero"),
                InlineKeyboardButton(text="🏆 Матчи", callback_data="menu:matches"),
            ],
            [
                InlineKeyboardButton(text="🎯 Опрос", callback_data="menu:poll"),
                InlineKeyboardButton(text="🧠 Викторина", callback_data="menu:quiz"),
            ],
            [
                InlineKeyboardButton(text="🎬 Клип / Хайлайт", callback_data="menu:clip"),
                InlineKeyboardButton(text="📊 Статус бота", callback_data="menu:status"),
            ],
            [
                InlineKeyboardButton(text="📢 Наш канал Dota Pulse", url=CHANNEL_URL),
            ],
        ]
    )


def _moderation_kb(draft_id: str, source_kind: Optional[str] = None) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="✅ Опубликовать", callback_data=f"pub:{draft_id}"),
            InlineKeyboardButton(text="✏️ Редактировать", callback_data=f"edit:{draft_id}"),
        ]
    ]
    second_row = []
    if source_kind:
        second_row.append(InlineKeyboardButton(text="🔄 Другой вариант", callback_data=f"regen:{draft_id}"))
    second_row.append(InlineKeyboardButton(text="❌ Отменить", callback_data=f"rej:{draft_id}"))
    rows.append(second_row)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _is_admin(user_id: int) -> bool:
    return ADMIN_ID != 0 and user_id == ADMIN_ID


def _append_signature(body: str) -> str:
    body = (body or "").strip()
    if "Dota Pulse" in body or "dotapulse_news" in body:
        return body
    if not body:
        return CHANNEL_SIGNATURE
    return f"{body}\n\n{CHANNEL_SIGNATURE}"


async def _send_draft_preview(bot: Bot, draft_id: str, draft: dict, label: str = "Черновик") -> None:
    """Отправляет админу в личку чистый предпросмотр черновика без дубля тега канала."""
    kb = _moderation_kb(draft_id, source_kind=draft.get("source_kind"))
    dtype = draft["type"]
    pm = draft.get("parse_mode", "HTML")

    if dtype == "photo":
        photo_src = draft.get("file_id") or FSInputFile(Path(draft["photo_path"]))
        caption = draft.get("caption", "")
        preview = f"📝 <b>{label}:</b>\n\n{caption}" if pm == "HTML" else f"📝 {label}:\n\n{caption}"
        if len(preview) > 1020:
            preview = preview[:1017] + "..."
        await bot.send_photo(ADMIN_ID, photo=photo_src, caption=preview, parse_mode=pm, reply_markup=kb)

    elif dtype == "video":
        video_src = draft.get("file_id") or FSInputFile(Path(draft["video_path"]))
        caption = draft.get("caption", "")
        preview = f"📝 <b>{label}:</b>\n\n{caption}" if pm == "HTML" else f"📝 {label}:\n\n{caption}"
        if len(preview) > 1020:
            preview = preview[:1017] + "..."
        await bot.send_video(ADMIN_ID, video=video_src, caption=preview, parse_mode=pm, reply_markup=kb)

    elif dtype == "animation":
        caption = draft.get("caption", "")
        preview = f"📝 <b>{label}:</b>\n\n{caption}" if pm == "HTML" else f"📝 {label}:\n\n{caption}"
        if len(preview) > 1020:
            preview = preview[:1017] + "..."
        await bot.send_animation(ADMIN_ID, animation=draft["file_id"], caption=preview, parse_mode=pm, reply_markup=kb)

    elif dtype == "text":
        text = draft.get("text", "")
        preview = f"📝 <b>{label}:</b>\n\n{text}" if pm == "HTML" else f"📝 {label}:\n\n{text}"
        await bot.send_message(
            ADMIN_ID,
            preview,
            parse_mode=pm,
            disable_web_page_preview=True,
            reply_markup=kb,
        )

    elif dtype in ("poll", "quiz"):
        options_lines = []
        correct_id = draft.get("correct_option_id")
        for idx, opt in enumerate(draft["options"]):
            mark = " ✅" if dtype == "quiz" and idx == correct_id else ""
            options_lines.append(f"• {html.escape(opt)}{mark}")
        extra = ""
        if dtype == "quiz" and draft.get("explanation"):
            extra = f"\n\n💡 <i>{html.escape(draft['explanation'])}</i>"
        await bot.send_message(
            ADMIN_ID,
            f"📝 <b>{label}:</b>\n\n<b>{html.escape(draft['question'])}</b>\n\n"
            + "\n".join(options_lines)
            + extra,
            parse_mode="HTML",
            reply_markup=kb,
        )


# --- Генераторы черновиков ---

async def send_news_draft(bot: Bot) -> None:
    news = await fetch_fresh_news()
    if not news:
        await bot.send_message(ADMIN_ID, "ℹ️ Новых неопубликованных новостей Dota 2 пока не нашлось.")
        return

    card_path = build_news_card(
        headline=news["title"],
        tag="КИБЕРСПОРТ",
        bg_image_path=news.get("image_path"),
    )

    caption = (
        f"🔥 <b>{html.escape(news['title'])}</b>\n\n"
        f"{html.escape(news['summary'])}\n\n"
        f"💬 Что думаете? Пишите в комментарии 👇\n\n"
        f"#киберспорт\n"
        f"{CHANNEL_SIGNATURE}"
    )

    draft_id = uuid.uuid4().hex[:10]
    drafts = _load_drafts()
    drafts[draft_id] = {
        "type": "photo",
        "photo_path": str(card_path),
        "caption": caption,
        "parse_mode": "HTML",
        "source_kind": "news",
    }
    _save_drafts(drafts)
    await _send_draft_preview(bot, draft_id, drafts[draft_id], label="Черновик новости")


async def send_meta_draft(bot: Bot) -> None:
    try:
        heroes = await fetch_top_meta_heroes(limit=3)
        if len(heroes) < 3:
            await bot.send_message(ADMIN_ID, "⚠️ Не удалось загрузить статистику OpenDota. Попробуйте позже.")
            return

        card_path = build_meta_card(heroes, title="ТОП-3 ГЕРОЯ ДЛЯ АПА ММР", mode="meta")
        h1, h2, h3 = heroes[0], heroes[1], heroes[2]

        caption = (
            f"📈 <b>Топ-3 героя для апа ММР прямо сейчас</b>\n\n"
            f"Свежая статистика пабликов (ранги Легенда–Титан):\n\n"
            f"1️⃣ <b>{h1['localized_name']}</b> ({h1['role_ru']}) — <b>{h1['winrate']}% побед</b>\n"
            f"2️⃣ <b>{h2['localized_name']}</b> ({h2['role_ru']}) — <b>{h2['winrate']}% побед</b>\n"
            f"3️⃣ <b>{h3['localized_name']}</b> ({h3['role_ru']}) — <b>{h3['winrate']}% побед</b>\n\n"
            f"💬 Кем сами апаете рейтинг на этой неделе? Делитесь в комментах 👇\n\n"
            f"#мета\n"
            f"{CHANNEL_SIGNATURE}"
        )

        draft_id = uuid.uuid4().hex[:10]
        drafts = _load_drafts()
        drafts[draft_id] = {
            "type": "photo",
            "photo_path": str(card_path),
            "caption": caption,
            "parse_mode": "HTML",
            "source_kind": "meta",
        }
        _save_drafts(drafts)
        await _send_draft_preview(bot, draft_id, drafts[draft_id], label="Черновик меты")
    except Exception as exc:
        logger.exception("Ошибка генерации карточки меты")
        await bot.send_message(ADMIN_ID, f"⚠️ Ошибка при сборке карточки меты: {exc}")


async def send_antimeta_draft(bot: Bot) -> None:
    try:
        heroes = await fetch_antimeta_heroes(limit=3)
        if len(heroes) < 3:
            await bot.send_message(ADMIN_ID, "⚠️ Не удалось загрузить статистику OpenDota.")
            return

        card_path = build_meta_card(heroes, title="АНТИ-МЕТА: КОГО НЕ ПИКАТЬ", mode="antimeta")
        h1, h2, h3 = heroes[0], heroes[1], heroes[2]

        caption = (
            f"📉 <b>Анти-мета патча: 3 героя, на которых сейчас тяжелее всего побеждать</b>\n\n"
            f"Худший винрейт в пабликах (ранги Легенда–Титан):\n\n"
            f"1️⃣ <b>{h1['localized_name']}</b> ({h1['role_ru']}) — <b>{h1['winrate']}% побед</b>\n"
            f"2️⃣ <b>{h2['localized_name']}</b> ({h2['role_ru']}) — <b>{h2['winrate']}% побед</b>\n"
            f"3️⃣ <b>{h3['localized_name']}</b> ({h3['role_ru']}) — <b>{h3['winrate']}% побед</b>\n\n"
            f"💬 Согласны или кто-то из них просто недооценён? Пишите в комментарии 👇\n\n"
            f"#мета\n"
            f"{CHANNEL_SIGNATURE}"
        )

        draft_id = uuid.uuid4().hex[:10]
        drafts = _load_drafts()
        drafts[draft_id] = {
            "type": "photo",
            "photo_path": str(card_path),
            "caption": caption,
            "parse_mode": "HTML",
            "source_kind": "antimeta",
        }
        _save_drafts(drafts)
        await _send_draft_preview(bot, draft_id, drafts[draft_id], label="Черновик анти-меты")
    except Exception as exc:
        logger.exception("Ошибка генерации анти-меты")
        await bot.send_message(ADMIN_ID, f"⚠️ Ошибка при сборке анти-меты: {exc}")


async def send_hero_day_draft(bot: Bot) -> None:
    try:
        hero = await fetch_hero_of_the_day()
        if not hero:
            await bot.send_message(ADMIN_ID, "⚠️ Не удалось загрузить данные героя дня.")
            return

        card_path = build_hero_day_card(hero)
        item_names = ", ".join(it["dname"] for it in (hero.get("items") or [])[:6])
        items_line = f"🛠 <b>Популярные предметы:</b> {html.escape(item_names)}\n\n" if item_names else ""

        caption = (
            f"⚔️ <b>Герой дня: {hero['localized_name']}</b>\n\n"
            f"🎯 Роль: <b>{hero['role_ru']}</b>\n"
            f"📊 Винрейт на Легенда–Титан: <b>{hero['winrate']}% побед</b>\n\n"
            f"{items_line}"
            f"💬 Играете на {hero['localized_name']} в этом патче? Что собираете первым слотом? 👇\n\n"
            f"#мета\n"
            f"{CHANNEL_SIGNATURE}"
        )

        draft_id = uuid.uuid4().hex[:10]
        drafts = _load_drafts()
        drafts[draft_id] = {
            "type": "photo",
            "photo_path": str(card_path),
            "caption": caption,
            "parse_mode": "HTML",
            "source_kind": "hero",
        }
        _save_drafts(drafts)
        await _send_draft_preview(bot, draft_id, drafts[draft_id], label="Черновик «Герой дня»")
    except Exception as exc:
        logger.exception("Ошибка генерации Героя дня")
        await bot.send_message(ADMIN_ID, f"⚠️ Ошибка при сборке Героя дня: {exc}")


async def send_matches_draft(bot: Bot) -> None:
    matches = await fetch_pro_matches(limit=4)
    if not matches:
        await bot.send_message(ADMIN_ID, "⚠️ Не удалось загрузить свежие матчи про-сцены.")
        return

    lines = []
    for m in matches:
        r_mark = "🏆 " if m["winner"] == m["radiant"] else ""
        d_mark = "🏆 " if m["winner"] == m["dire"] else ""
        lines.append(
            f"▪️ <b>{r_mark}{html.escape(m['radiant'])}</b> {m['radiant_score']} : {m['dire_score']} "
            f"<b>{d_mark}{html.escape(m['dire'])}</b> ({m['duration_min']} мин)\n"
            f"   <i>{html.escape(m['league'])}</i>"
        )

    top_match = matches[0]
    hl_url = await find_match_highlight_url(top_match["radiant"], top_match["dire"])
    hl_video = await cut_youtube_highlight(hl_url) if hl_url else None

    hl_block = (
        f'\n\n🎬 <b>Полный хайлайт {html.escape(top_match["radiant"])} vs {html.escape(top_match["dire"])}:</b> '
        f'<a href="{hl_url}">Смотреть на YouTube</a>'
        if hl_url
        else ""
    )

    caption = (
        f"🏆 <b>Свежие результаты матчей про-сцены Dota 2</b>\n\n"
        + "\n\n".join(lines)
        + hl_block
        + f"\n\n💬 За какой матч болели? Пишите в комментарии 👇\n\n"
        f"#киберспорт\n"
        f"{CHANNEL_SIGNATURE}"
    )

    draft_id = uuid.uuid4().hex[:10]
    drafts = _load_drafts()
    if hl_video:
        drafts[draft_id] = {
            "type": "video",
            "video_path": str(hl_video),
            "caption": caption,
            "parse_mode": "HTML",
            "source_kind": "matches",
        }
    else:
        card_path = build_news_card(
            headline=f"{top_match['radiant']} vs {top_match['dire']} — свежие итоги про-сцены",
            tag="ПРО-СЦЕНА",
        )
        drafts[draft_id] = {
            "type": "photo",
            "photo_path": str(card_path),
            "caption": caption,
            "parse_mode": "HTML",
            "source_kind": "matches",
        }
    _save_drafts(drafts)
    await _send_draft_preview(bot, draft_id, drafts[draft_id], label="Черновик матчей")


async def send_clip_draft(bot: Bot) -> None:
    clip = await fetch_fresh_clip()
    if not clip:
        await bot.send_message(ADMIN_ID, "⚠️ Не удалось найти свежий видео-клип прямо сейчас. Попробуйте чуть позже.")
        return

    hint = (clip.get("caption_hint") or "").strip()
    lead = f"🎬 {html.escape(hint)}\n\n" if hint else "🎬 Момент дня из Dota 2\n\n"
    caption = f"{lead}#мемы\n{CHANNEL_SIGNATURE}"

    draft_id = uuid.uuid4().hex[:10]
    drafts = _load_drafts()
    drafts[draft_id] = {
        "type": "video",
        "video_path": str(clip["video_path"]),
        "caption": caption,
        "parse_mode": "HTML",
        "source_kind": "clip",
    }
    _save_drafts(drafts)
    await _send_draft_preview(bot, draft_id, drafts[draft_id], label="Черновик клипа")


async def send_meme_draft(bot: Bot) -> None:
    meme = await fetch_fresh_meme()
    if not meme:
        await bot.send_message(ADMIN_ID, "⚠️ Не удалось найти новый мем прямо сейчас. Попробуйте ещё раз чуть позже.")
        return

    hint = (meme.get("caption_hint") or "").strip()
    lead = f"😂 {html.escape(hint)}\n\n" if hint else "😂 Жиза пабликов Dota 2\n\n"
    caption = f"{lead}#мемы\n{CHANNEL_SIGNATURE}"

    draft_id = uuid.uuid4().hex[:10]
    drafts = _load_drafts()
    drafts[draft_id] = {
        "type": "photo",
        "photo_path": str(meme["image_path"]),
        "caption": caption,
        "parse_mode": "HTML",
        "source_kind": "meme",
    }
    _save_drafts(drafts)
    await _send_draft_preview(bot, draft_id, drafts[draft_id], label="Черновик мема")


async def send_poll_draft(bot: Bot) -> None:
    poll = get_next_poll()
    draft_id = uuid.uuid4().hex[:10]
    drafts = _load_drafts()
    drafts[draft_id] = {
        "type": "poll",
        "question": poll["question"],
        "options": poll["options"],
        "source_kind": "poll",
    }
    _save_drafts(drafts)
    await _send_draft_preview(bot, draft_id, drafts[draft_id], label="Черновик опроса")


async def send_quiz_draft(bot: Bot) -> None:
    quiz = get_next_quiz()
    draft_id = uuid.uuid4().hex[:10]
    drafts = _load_drafts()
    drafts[draft_id] = {
        "type": "quiz",
        "question": quiz["question"],
        "options": quiz["options"],
        "correct_option_id": quiz["correct_option_id"],
        "explanation": quiz.get("explanation", ""),
        "source_kind": "quiz",
    }
    _save_drafts(drafts)
    await _send_draft_preview(bot, draft_id, drafts[draft_id], label="Черновик викторины")


async def monitor_valve_patches(bot: Bot) -> None:
    patch = await check_new_valve_patch(seed_only=False)
    if not patch:
        return
    card_path = build_news_card(headline=patch["title"], tag="ПАТЧ DOTA 2")
    caption = (
        f"🚨 <b>МОЛНИЯ: Вышло обновление Dota 2!</b>\n\n"
        f"<b>{html.escape(patch['title'])}</b>\n\n"
        f"{html.escape(patch['summary'])}\n\n"
        f"💬 Как вам изменения? Пишите в комментарии 👇\n\n"
        f"#патчи\n"
        f"{CHANNEL_SIGNATURE}"
    )
    draft_id = uuid.uuid4().hex[:10]
    drafts = _load_drafts()
    drafts[draft_id] = {
        "type": "photo",
        "photo_path": str(card_path),
        "caption": caption,
        "parse_mode": "HTML",
    }
    _save_drafts(drafts)
    await _send_draft_preview(bot, draft_id, drafts[draft_id], label="🚨 СРОЧНЫЙ ЧЕРНОВИК ПАТЧА")


# --- Команды администратора ---

@dp.message(Command("start"))
async def cmd_start(message: Message) -> None:
    if not _is_admin(message.from_user.id):
        await message.answer("⛔ Этот бот обслуживает только администратора канала.")
        return

    await message.answer(
        f"⚡ <b>Dota Pulse Bot v3 запущен!</b>\n\n"
        f"Канал: <code>{CHANNEL_ID}</code>\n"
        f"Расписание черновиков ({TIMEZONE}):\n"
        f"• <b>{NEWS_HOUR:02d}:00</b> — новость с карточкой\n"
        f"• <b>{META_HOUR:02d}:00</b> — топ-3 меты\n"
        f"• <b>{MEME_HOUR:02d}:00</b> — свежий Dota-мем\n"
        f"• <b>{POLL_HOUR:02d}:00</b> — опрос\n"
        f"• <b>каждый час</b> — авто-монитор новых патчей Valve 🚨\n\n"
        f"<b>Команды:</b>\n"
        f"/news — новость с фирменной карточкой\n"
        f"/meta — топ-3 героя для апа ММР\n"
        f"/antimeta — анти-мета (кого не пикать)\n"
        f"/hero — герой дня + рабочий билд\n"
        f"/matches — свежие итоги про-матчей\n"
        f"/meme — свежий мем Dota 2\n"
        f"/poll — нативный опрос\n"
        f"/quiz — нативная викторина\n"
        f"/status — статус бота\n"
        f"/cancel — отменить редактирование\n\n"
        f"💡 <b>Авто-оформитель:</b> просто скиньте боту любое фото, видео, гифку или текст — он сам добавит подпись {CHANNEL_SIGNATURE} и кнопки публикации!\n\n"
        f"👇 Выберите действие:",
        parse_mode="HTML",
        disable_web_page_preview=True,
        reply_markup=_start_inline_menu_kb(),
    )


@dp.message(Command("status"))
async def cmd_status(message: Message) -> None:
    if not _is_admin(message.from_user.id):
        return
    drafts = _load_drafts()
    await message.answer(
        f"✅ Бот работает в штатном режиме (v3).\n"
        f"Канал: <code>{CHANNEL_ID}</code>\n"
        f"Черновиков в ожидании: <b>{len(drafts)}</b>\n"
        f"Монитор патчей Valve: <b>активен</b> 🚨",
        parse_mode="HTML",
    )


@dp.message(Command("cancel"))
async def cmd_cancel(message: Message) -> None:
    if not _is_admin(message.from_user.id):
        return
    if EDITING_DRAFT.pop(message.from_user.id, None):
        await message.answer("↩️ Редактирование отменено.")
    else:
        await message.answer("Сейчас никакой пост не редактируется.")


@dp.message(Command("news"))
async def cmd_news(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    await message.answer("⏳ Ищу свежую новость Dota 2 и собираю карточку...")
    await send_news_draft(bot)


@dp.message(Command("meta"))
async def cmd_meta(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    await message.answer("⏳ Собираю карточку Топ-3 меты...")
    await send_meta_draft(bot)


@dp.message(Command("antimeta"))
async def cmd_antimeta(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    await message.answer("⏳ Собираю карточку Анти-меты...")
    await send_antimeta_draft(bot)


@dp.message(Command("hero"))
async def cmd_hero(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    await message.answer("⏳ Загружаю Героя дня и его популярный билд...")
    await send_hero_day_draft(bot)


@dp.message(Command("matches"))
async def cmd_matches(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    await message.answer("⏳ Загружаю свежие матчи про-сцены...")
    await send_matches_draft(bot)


@dp.message(Command("clip"))
async def cmd_clip(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    await message.answer("⏳ Ищу свежий клип / нарезку по Dota 2...")
    await send_clip_draft(bot)


@dp.message(Command("meme"))
async def cmd_meme(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    await message.answer("⏳ Ищу свежий Dota 2 мем...")
    await send_meme_draft(bot)


@dp.message(Command("poll"))
async def cmd_poll(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    await send_poll_draft(bot)


@dp.message(Command("quiz"))
async def cmd_quiz(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    await send_quiz_draft(bot)


@dp.message(F.text.in_(MENU_BUTTONS.keys()))
async def handle_menu_button(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    # Если пользователь нажал кнопку меню — выходим из режима редактирования и запускаем действие
    EDITING_DRAFT.pop(message.from_user.id, None)
    action = MENU_BUTTONS[message.text]
    if action == "status":
        await cmd_status(message)
    elif action == "news":
        await cmd_news(message, bot)
    elif action == "meta":
        await cmd_meta(message, bot)
    elif action == "antimeta":
        await cmd_antimeta(message, bot)
    elif action == "hero":
        await cmd_hero(message, bot)
    elif action == "matches":
        await cmd_matches(message, bot)
    elif action == "meme":
        await cmd_meme(message, bot)
    elif action == "poll":
        await cmd_poll(message, bot)
    elif action == "quiz":
        await cmd_quiz(message, bot)


# --- Редактирование ИЛИ авто-оформитель своих постов ---

@dp.message(F.photo | F.video | F.animation | F.text)
async def handle_admin_media_or_edit(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    # Игнорируем неизвестные слэш-команды
    if message.text and message.text.startswith("/"):
        return

    draft_id = EDITING_DRAFT.get(message.from_user.id)

    # 1. Если админ сейчас редактирует существующий черновик
    if draft_id:
        drafts = _load_drafts()
        draft = drafts.get(draft_id)
        if not draft:
            EDITING_DRAFT.pop(message.from_user.id, None)
            await message.answer("⚠️ Этот черновик уже удалён или опубликован.")
            return

        dtype = draft["type"]
        if dtype in ("poll", "quiz"):
            raw = (message.text or "").strip()
            lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
            if len(lines) < 3:
                await message.answer(
                    "⚠️ Отправьте минимум 3 строки:\n"
                    "1-я строка — вопрос\n"
                    "2-я и далее — варианты ответа (от 2 до 10).\n"
                    "Для отмены нажмите /cancel"
                )
                return
            draft["question"] = lines[0][:255]
            draft["options"] = [opt[:100] for opt in lines[1:11]]
            if dtype == "quiz" and draft.get("correct_option_id", 0) >= len(draft["options"]):
                draft["correct_option_id"] = 0

        elif dtype in ("photo", "video", "animation"):
            if message.photo:
                file_info = await bot.get_file(message.photo[-1].file_id)
                new_path = MEDIA_DIR / f"custom_{uuid.uuid4().hex[:8]}.jpg"
                await bot.download_file(file_info.file_path, destination=new_path)
                draft["type"] = "photo"
                draft["photo_path"] = str(new_path)
                draft.pop("file_id", None)
                if message.caption:
                    draft["caption"] = _append_signature(html.escape(message.caption))
                    draft["parse_mode"] = "HTML"
            elif message.video:
                draft["type"] = "video"
                draft["file_id"] = message.video.file_id
                if message.caption:
                    draft["caption"] = _append_signature(html.escape(message.caption))
                    draft["parse_mode"] = "HTML"
            elif message.animation:
                draft["type"] = "animation"
                draft["file_id"] = message.animation.file_id
                if message.caption:
                    draft["caption"] = _append_signature(html.escape(message.caption))
                    draft["parse_mode"] = "HTML"
            elif message.text:
                draft["caption"] = _append_signature(html.escape(message.text))
                draft["parse_mode"] = "HTML"

        elif dtype == "text":
            if message.photo:
                file_info = await bot.get_file(message.photo[-1].file_id)
                new_path = MEDIA_DIR / f"custom_{uuid.uuid4().hex[:8]}.jpg"
                await bot.download_file(file_info.file_path, destination=new_path)
                draft["type"] = "photo"
                draft["photo_path"] = str(new_path)
                draft["caption"] = _append_signature(html.escape(message.caption or draft.get("text", "")))
                draft["parse_mode"] = "HTML"
            elif message.text:
                draft["text"] = _append_signature(html.escape(message.text))
                draft["parse_mode"] = "HTML"

        drafts[draft_id] = draft
        _save_drafts(drafts)
        EDITING_DRAFT.pop(message.from_user.id, None)

        await message.answer("✅ Черновик обновлён!")
        await _send_draft_preview(bot, draft_id, draft, label="Обновлённый черновик")
        return

    # 2. Авто-оформитель: админ просто скинул своё фото/видео/гифку/текст для канала
    new_id = uuid.uuid4().hex[:10]
    drafts = _load_drafts()

    if message.photo:
        caption = _append_signature(html.escape(message.caption or ""))
        drafts[new_id] = {
            "type": "photo",
            "file_id": message.photo[-1].file_id,
            "caption": caption,
            "parse_mode": "HTML",
        }
    elif message.video:
        caption = _append_signature(html.escape(message.caption or ""))
        drafts[new_id] = {
            "type": "video",
            "file_id": message.video.file_id,
            "caption": caption,
            "parse_mode": "HTML",
        }
    elif message.animation:
        caption = _append_signature(html.escape(message.caption or ""))
        drafts[new_id] = {
            "type": "animation",
            "file_id": message.animation.file_id,
            "caption": caption,
            "parse_mode": "HTML",
        }
    elif message.text:
        text = _append_signature(html.escape(message.text))
        drafts[new_id] = {
            "type": "text",
            "text": text,
            "parse_mode": "HTML",
        }
    else:
        return

    _save_drafts(drafts)
    await _send_draft_preview(bot, new_id, drafts[new_id], label="Ваш пост готов")


@dp.callback_query(F.data.startswith("menu:"))
async def cb_main_menu(callback: CallbackQuery, bot: Bot) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return

    EDITING_DRAFT.pop(callback.from_user.id, None)
    action = callback.data.split(":", 1)[1]
    await callback.answer()

    if action == "status":
        drafts = _load_drafts()
        await bot.send_message(
            ADMIN_ID,
            f"✅ Бот работает в штатном режиме (v3).\n"
            f"Канал: <code>{CHANNEL_ID}</code>\n"
            f"Черновиков в ожидании: <b>{len(drafts)}</b>\n"
            f"Монитор патчей Valve: <b>активен</b> 🚨",
            parse_mode="HTML",
        )
    elif action == "news":
        await bot.send_message(ADMIN_ID, "⏳ Ищу свежую новость Dota 2 и собираю карточку...")
        await send_news_draft(bot)
    elif action == "meta":
        await bot.send_message(ADMIN_ID, "⏳ Собираю карточку Топ-3 меты...")
        await send_meta_draft(bot)
    elif action == "antimeta":
        await bot.send_message(ADMIN_ID, "⏳ Собираю карточку Анти-меты...")
        await send_antimeta_draft(bot)
    elif action == "hero":
        await bot.send_message(ADMIN_ID, "⏳ Загружаю Героя дня и его популярный билд...")
        await send_hero_day_draft(bot)
    elif action == "matches":
        await bot.send_message(ADMIN_ID, "⏳ Загружаю свежие матчи про-сцены...")
        await send_matches_draft(bot)
    elif action == "meme":
        await bot.send_message(ADMIN_ID, "⏳ Ищу свежий Dota 2 мем...")
        await send_meme_draft(bot)
    elif action == "clip":
        await bot.send_message(ADMIN_ID, "⏳ Ищу свежий клип / нарезку по Dota 2...")
        await send_clip_draft(bot)
    elif action == "poll":
        await send_poll_draft(bot)
    elif action == "quiz":
        await send_quiz_draft(bot)


# --- Кнопки модерации ---

@dp.callback_query(F.data.startswith("regen:"))
async def cb_regen(callback: CallbackQuery, bot: Bot) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return

    draft_id = callback.data.split(":", 1)[1]
    drafts = _load_drafts()
    draft = drafts.pop(draft_id, None)
    _save_drafts(drafts)

    if EDITING_DRAFT.get(callback.from_user.id) == draft_id:
        EDITING_DRAFT.pop(callback.from_user.id, None)

    await callback.message.edit_reply_markup(reply_markup=None)
    if not draft or not draft.get("source_kind"):
        await callback.answer("Невозможно перегенерировать этот черновик.", show_alert=True)
        return

    kind = draft["source_kind"]
    await callback.answer("🔄 Ищу другой вариант...")

    generators = {
        "news": send_news_draft,
        "meta": send_meta_draft,
        "antimeta": send_antimeta_draft,
        "hero": send_hero_day_draft,
        "matches": send_matches_draft,
        "meme": send_meme_draft,
        "clip": send_clip_draft,
        "poll": send_poll_draft,
        "quiz": send_quiz_draft,
    }
    fn = generators.get(kind)
    if fn:
        await fn(bot)


@dp.callback_query(F.data.startswith("edit:"))
async def cb_edit(callback: CallbackQuery) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return

    draft_id = callback.data.split(":", 1)[1]
    drafts = _load_drafts()
    draft = drafts.get(draft_id)
    if not draft:
        await callback.answer("Черновик уже обработан или устарел.", show_alert=True)
        return

    EDITING_DRAFT[callback.from_user.id] = draft_id
    await callback.answer("Режим редактирования включён")

    if draft["type"] in ("poll", "quiz"):
        hint = (
            "✏️ <b>Редактирование опроса / викторины</b>\n\n"
            "Отправьте одним сообщением:\n"
            "• 1-я строка — вопрос\n"
            "• следующие строки — варианты ответа\n\n"
            "Для отмены нажмите /cancel"
        )
    else:
        hint = (
            "✏️ <b>Редактирование поста</b>\n\n"
            "Отправьте в ответ:\n"
            "• <b>новый текст</b> (подпись ⚡ Dota Pulse добавится сама), или\n"
            "• <b>новое фото / видео</b> (можно сразу с подписью).\n\n"
            "Для отмены нажмите /cancel"
        )
    await callback.message.reply(hint, parse_mode="HTML")


@dp.callback_query(F.data.startswith("pub:"))
async def cb_publish(callback: CallbackQuery, bot: Bot) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return

    draft_id = callback.data.split(":", 1)[1]
    drafts = _load_drafts()
    draft = drafts.pop(draft_id, None)
    if not draft:
        await callback.answer("Черновик уже обработан или устарел.", show_alert=True)
        return

    if EDITING_DRAFT.get(callback.from_user.id) == draft_id:
        EDITING_DRAFT.pop(callback.from_user.id, None)

    try:
        pm = draft.get("parse_mode")
        dtype = draft["type"]
        if dtype == "text":
            await bot.send_message(
                CHANNEL_ID,
                text=draft["text"],
                parse_mode=pm,
                disable_web_page_preview=True,
            )
        elif dtype == "photo":
            photo_src = draft.get("file_id") or FSInputFile(Path(draft["photo_path"]))
            await bot.send_photo(
                CHANNEL_ID,
                photo=photo_src,
                caption=draft.get("caption", ""),
                parse_mode=pm,
            )
        elif dtype == "video":
            video_src = draft.get("file_id") or FSInputFile(Path(draft["video_path"]))
            await bot.send_video(
                CHANNEL_ID,
                video=video_src,
                caption=draft.get("caption", ""),
                parse_mode=pm,
            )
        elif dtype == "animation":
            await bot.send_animation(
                CHANNEL_ID,
                animation=draft["file_id"],
                caption=draft.get("caption", ""),
                parse_mode=pm,
            )
        elif dtype == "poll":
            await bot.send_poll(
                CHANNEL_ID,
                question=draft["question"],
                options=draft["options"],
                is_anonymous=True,
            )
        elif dtype == "quiz":
            await bot.send_poll(
                CHANNEL_ID,
                question=draft["question"],
                options=draft["options"],
                type="quiz",
                correct_option_id=draft.get("correct_option_id", 0),
                explanation=draft.get("explanation") or None,
                is_anonymous=True,
            )

        _save_drafts(drafts)
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.answer("✅ Опубликовано в канал!", show_alert=False)
        await callback.message.reply("✅ Опубликовано!")
    except Exception as exc:
        logger.exception("Ошибка публикации в канал")
        await callback.answer(f"Ошибка: {exc}", show_alert=True)


@dp.callback_query(F.data.startswith("rej:"))
async def cb_reject(callback: CallbackQuery) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return

    draft_id = callback.data.split(":", 1)[1]
    drafts = _load_drafts()
    drafts.pop(draft_id, None)
    _save_drafts(drafts)

    if EDITING_DRAFT.get(callback.from_user.id) == draft_id:
        EDITING_DRAFT.pop(callback.from_user.id, None)

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("❌ Черновик отменён.")
    await callback.message.reply("❌ Черновик отменён.")


async def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN в .env / переменных окружения")
    if not ADMIN_ID:
        raise RuntimeError("Не задан ADMIN_ID в .env / переменных окружения")

    bot = Bot(token=BOT_TOKEN)
    tz = pytz.timezone(TIMEZONE)

    # Регистрируем системное меню команд Telegram (кнопка «Меню» слева от поля ввода)
    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Открыть главное меню"),
            BotCommand(command="news", description="Свежая новость с карточкой"),
            BotCommand(command="meme", description="Найти свежий Dota-мем"),
            BotCommand(command="meta", description="Топ-3 героя для апа ММР"),
            BotCommand(command="antimeta", description="Анти-мета: кого не пикать"),
            BotCommand(command="hero", description="Герой дня + рабочий билд"),
            BotCommand(command="matches", description="Итоги матчей про-сцены"),
            BotCommand(command="clip", description="Нарезка / смешной клип Dota 2"),
            BotCommand(command="poll", description="Создать опрос"),
            BotCommand(command="quiz", description="Создать викторину"),
            BotCommand(command="status", description="Статус бота"),
            BotCommand(command="cancel", description="Отменить редактирование"),
        ]
    )

    # При первом старте запоминаем текущие патчи Valve, чтобы слать только новые
    await check_new_valve_patch(seed_only=True)

    scheduler = AsyncIOScheduler(timezone=tz)
    scheduler.add_job(send_news_draft, CronTrigger(hour=NEWS_HOUR, minute=0, timezone=tz), args=[bot])
    scheduler.add_job(send_meta_draft, CronTrigger(hour=META_HOUR, minute=0, timezone=tz), args=[bot])
    scheduler.add_job(send_meme_draft, CronTrigger(hour=MEME_HOUR, minute=0, timezone=tz), args=[bot])
    scheduler.add_job(send_poll_draft, CronTrigger(hour=POLL_HOUR, minute=0, timezone=tz), args=[bot])
    scheduler.add_job(monitor_valve_patches, IntervalTrigger(minutes=PATCH_CHECK_MINUTES), args=[bot])
    scheduler.start()

    logger.info("Dota Pulse Bot v3 started. Channel=%s, Admin=%s, TZ=%s", CHANNEL_ID, ADMIN_ID, TIMEZONE)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
