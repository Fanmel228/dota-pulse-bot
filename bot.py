import asyncio
import json
import logging
import uuid
from pathlib import Path

import pytz
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from card_maker import build_meta_card
from config import (
    ADMIN_ID,
    BOT_TOKEN,
    CHANNEL_ID,
    DATA_DIR,
    META_HOUR,
    NEWS_HOUR,
    POLL_HOUR,
    TIMEZONE,
)
from dota_data import fetch_fresh_news, fetch_top_meta_heroes, get_next_poll

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("dota-pulse-bot")

DRAFTS_FILE = DATA_DIR / "pending_drafts.json"

dp = Dispatcher()


def _load_drafts() -> dict:
    if DRAFTS_FILE.exists():
        try:
            return json.loads(DRAFTS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save_drafts(drafts: dict) -> None:
    DRAFTS_FILE.write_text(json.dumps(drafts, ensure_ascii=False, indent=2), encoding="utf-8")


def _moderation_kb(draft_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Опубликовать в канал", callback_data=f"pub:{draft_id}"),
                InlineKeyboardButton(text="❌ Отклонить", callback_data=f"rej:{draft_id}"),
            ]
        ]
    )


def _is_admin(user_id: int) -> bool:
    return ADMIN_ID != 0 and user_id == ADMIN_ID


async def send_news_draft(bot: Bot) -> None:
    news = await fetch_fresh_news()
    if not news:
        await bot.send_message(ADMIN_ID, "ℹ️ Новых неопубликованных новостей Dota 2 пока не нашлось.")
        return

    text = (
        f"🔥 <b>{news['title']}</b>\n\n"
        f"{news['summary']}\n\n"
        f"💬 Что думаете по этому поводу? Пишите в комментарии 👇\n\n"
        f"#киберспорт\n"
        f"⚡ Dota Pulse ({CHANNEL_ID})"
    )

    draft_id = uuid.uuid4().hex[:10]
    drafts = _load_drafts()
    drafts[draft_id] = {"type": "text", "text": text, "parse_mode": "HTML"}
    _save_drafts(drafts)

    await bot.send_message(
        ADMIN_ID,
        f"📝 <b>Черновик новости для {CHANNEL_ID}:</b>\n\n{text}",
        parse_mode="HTML",
        reply_markup=_moderation_kb(draft_id),
    )


async def send_meta_draft(bot: Bot) -> None:
    try:
        heroes = await fetch_top_meta_heroes(limit=3)
        if len(heroes) < 3:
            await bot.send_message(ADMIN_ID, "⚠️ Не удалось загрузить статистику OpenDota. Попробуйте позже.")
            return

        card_path = build_meta_card(heroes)
        h1, h2, h3 = heroes[0], heroes[1], heroes[2]

        caption = (
            f"📈 <b>Топ-3 героя для апа ММР прямо сейчас</b>\n\n"
            f"Свежая статистика пабликов (ранги Legend–Immortal):\n\n"
            f"1️⃣ <b>{h1['localized_name']}</b> ({h1['role_ru']}) — <b>{h1['winrate']}% WR</b>\n"
            f"2️⃣ <b>{h2['localized_name']}</b> ({h2['role_ru']}) — <b>{h2['winrate']}% WR</b>\n"
            f"3️⃣ <b>{h3['localized_name']}</b> ({h3['role_ru']}) — <b>{h3['winrate']}% WR</b>\n\n"
            f"💬 Кем сами апаете рейтинг на этой неделе? Делитесь в комментах 👇\n\n"
            f"#мета\n"
            f"⚡ Dota Pulse ({CHANNEL_ID})"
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

        await bot.send_photo(
            ADMIN_ID,
            photo=FSInputFile(card_path),
            caption=f"📝 <b>Черновик карточки меты для {CHANNEL_ID}:</b>\n\n{caption}",
            parse_mode="HTML",
            reply_markup=_moderation_kb(draft_id),
        )
    except Exception as exc:
        logger.exception("Ошибка генерации карточки меты")
        await bot.send_message(ADMIN_ID, f"⚠️ Ошибка при сборке карточки меты: {exc}")


async def send_poll_draft(bot: Bot) -> None:
    poll = get_next_poll()
    draft_id = uuid.uuid4().hex[:10]
    drafts = _load_drafts()
    drafts[draft_id] = {
        "type": "poll",
        "question": poll["question"],
        "options": poll["options"],
    }
    _save_drafts(drafts)

    options_preview = "\n".join(f"• {opt}" for opt in poll["options"])
    preview = (
        f"📝 <b>Черновик опроса для {CHANNEL_ID}:</b>\n\n"
        f"<b>{poll['question']}</b>\n\n"
        f"{options_preview}"
    )
    await bot.send_message(
        ADMIN_ID,
        preview,
        parse_mode="HTML",
        reply_markup=_moderation_kb(draft_id),
    )


# --- Команды администратора ---

@dp.message(Command("start"))
async def cmd_start(message: Message) -> None:
    if not _is_admin(message.from_user.id):
        await message.answer("⛔ Этот бот обслуживает только администратора канала.")
        return

    await message.answer(
        f"⚡ <b>Dota Pulse Bot запущен!</b>\n\n"
        f"Канал: <code>{CHANNEL_ID}</code>\n"
        f"Расписание черновиков ({TIMEZONE}):\n"
        f"• <b>{NEWS_HOUR:02d}:00</b> — свежая новость\n"
        f"• <b>{META_HOUR:02d}:00</b> — карточка меты (официальные арты Dota 2)\n"
        f"• <b>{POLL_HOUR:02d}:00</b> — нативный опрос\n\n"
        f"<b>Ручные команды:</b>\n"
        f"/news — прислать черновик новости сейчас\n"
        f"/meta — собрать карточку меты сейчас\n"
        f"/poll — прислать черновик опроса сейчас\n"
        f"/status — проверить статус бота",
        parse_mode="HTML",
    )


@dp.message(Command("status"))
async def cmd_status(message: Message) -> None:
    if not _is_admin(message.from_user.id):
        return
    drafts = _load_drafts()
    await message.answer(
        f"✅ Бот работает в штатном режиме.\n"
        f"Канал: <code>{CHANNEL_ID}</code>\n"
        f"Черновиков в ожидании: <b>{len(drafts)}</b>",
        parse_mode="HTML",
    )


@dp.message(Command("news"))
async def cmd_news(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    await message.answer("⏳ Ищу свежую новость по Dota 2...")
    await send_news_draft(bot)


@dp.message(Command("meta"))
async def cmd_meta(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    await message.answer("⏳ Загружаю статистику OpenDota и собираю карточку из официальных артов...")
    await send_meta_draft(bot)


@dp.message(Command("poll"))
async def cmd_poll(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    await send_poll_draft(bot)


# --- Кнопки модерации в личке ---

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

    try:
        if draft["type"] == "text":
            await bot.send_message(
                CHANNEL_ID,
                text=draft["text"],
                parse_mode=draft.get("parse_mode", "HTML"),
            )
        elif draft["type"] == "photo":
            photo_path = Path(draft["photo_path"])
            await bot.send_photo(
                CHANNEL_ID,
                photo=FSInputFile(photo_path),
                caption=draft["caption"],
                parse_mode=draft.get("parse_mode", "HTML"),
            )
        elif draft["type"] == "poll":
            await bot.send_poll(
                CHANNEL_ID,
                question=draft["question"],
                options=draft["options"],
                is_anonymous=True,
            )

        _save_drafts(drafts)
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.answer("✅ Опубликовано в канал!", show_alert=False)
        await callback.message.reply(f"✅ Опубликовано в {CHANNEL_ID}!")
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

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("❌ Черновик отклонён.")
    await callback.message.reply("❌ Черновик пропущен.")


async def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN в .env / переменных окружения")
    if not ADMIN_ID:
        raise RuntimeError("Не задан ADMIN_ID в .env / переменных окружения")

    bot = Bot(token=BOT_TOKEN)
    tz = pytz.timezone(TIMEZONE)

    scheduler = AsyncIOScheduler(timezone=tz)
    scheduler.add_job(send_news_draft, CronTrigger(hour=NEWS_HOUR, minute=0, timezone=tz), args=[bot])
    scheduler.add_job(send_meta_draft, CronTrigger(hour=META_HOUR, minute=0, timezone=tz), args=[bot])
    scheduler.add_job(send_poll_draft, CronTrigger(hour=POLL_HOUR, minute=0, timezone=tz), args=[bot])
    scheduler.start()

    logger.info("Dota Pulse Bot started. Channel=%s, Admin=%s, TZ=%s", CHANNEL_ID, ADMIN_ID, TIMEZONE)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
