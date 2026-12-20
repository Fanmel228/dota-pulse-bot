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

from card_maker import build_meta_card, build_news_card
from config import (
    ADMIN_ID,
    BOT_TOKEN,
    CHANNEL_ID,
    DATA_DIR,
    MEDIA_DIR,
    MEME_HOUR,
    META_HOUR,
    NEWS_HOUR,
    POLL_HOUR,
    TIMEZONE,
)
from dota_data import (
    fetch_fresh_meme,
    fetch_fresh_news,
    fetch_top_meta_heroes,
    get_next_poll,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("dota-pulse-bot")

DRAFTS_FILE = DATA_DIR / "pending_drafts.json"

dp = Dispatcher()
# Хранит draft_id, который админ сейчас редактирует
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


def _moderation_kb(draft_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Опубликовать", callback_data=f"pub:{draft_id}"),
                InlineKeyboardButton(text="✏️ Редактировать", callback_data=f"edit:{draft_id}"),
            ],
            [
                InlineKeyboardButton(text="❌ Отменить", callback_data=f"rej:{draft_id}"),
            ],
        ]
    )


def _is_admin(user_id: int) -> bool:
    return ADMIN_ID != 0 and user_id == ADMIN_ID


async def _send_draft_preview(bot: Bot, draft_id: str, draft: dict, label: str = "Черновик") -> None:
    """Отправляет админу в личку предпросмотр черновика с кнопками модерации."""
    kb = _moderation_kb(draft_id)
    dtype = draft["type"]

    if dtype == "photo":
        photo_path = Path(draft["photo_path"])
        caption = draft.get("caption", "")
        preview_caption = f"📝 <b>{label} для {CHANNEL_ID}:</b>\n\n{caption}"
        if len(preview_caption) > 1020:
            preview_caption = preview_caption[:1017] + "..."
        await bot.send_photo(
            ADMIN_ID,
            photo=FSInputFile(photo_path),
            caption=preview_caption,
            parse_mode=draft.get("parse_mode", "HTML"),
            reply_markup=kb,
        )
    elif dtype == "text":
        await bot.send_message(
            ADMIN_ID,
            f"📝 <b>{label} для {CHANNEL_ID}:</b>\n\n{draft['text']}",
            parse_mode=draft.get("parse_mode", "HTML"),
            reply_markup=kb,
        )
    elif dtype == "poll":
        options_preview = "\n".join(f"• {opt}" for opt in draft["options"])
        await bot.send_message(
            ADMIN_ID,
            f"📝 <b>{label} опроса для {CHANNEL_ID}:</b>\n\n"
            f"<b>{draft['question']}</b>\n\n{options_preview}",
            parse_mode="HTML",
            reply_markup=kb,
        )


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
        f"🔥 <b>{news['title']}</b>\n\n"
        f"{news['summary']}\n\n"
        f"💬 Что думаете по этому поводу? Пишите в комментарии 👇\n\n"
        f"#киберспорт\n"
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

    await _send_draft_preview(bot, draft_id, drafts[draft_id], label="Черновик новости")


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

        await _send_draft_preview(bot, draft_id, drafts[draft_id], label="Черновик карточки меты")
    except Exception as exc:
        logger.exception("Ошибка генерации карточки меты")
        await bot.send_message(ADMIN_ID, f"⚠️ Ошибка при сборке карточки меты: {exc}")


async def send_meme_draft(bot: Bot) -> None:
    meme = await fetch_fresh_meme()
    if not meme:
        await bot.send_message(
            ADMIN_ID,
            "⚠️ Не удалось найти новый мем прямо сейчас (источники временно недоступны или всё уже было). Попробуйте ещё раз чуть позже.",
        )
        return

    hint = (meme.get("caption_hint") or "").strip()
    lead = f"😂 {hint}\n\n" if hint else "😂 Жиза пабликов Dota 2\n\n"
    caption = f"{lead}#мемы\n⚡ Dota Pulse ({CHANNEL_ID})"

    draft_id = uuid.uuid4().hex[:10]
    drafts = _load_drafts()
    drafts[draft_id] = {
        "type": "photo",
        "photo_path": str(meme["image_path"]),
        "caption": caption,
        "parse_mode": "HTML",
    }
    _save_drafts(drafts)

    await _send_draft_preview(bot, draft_id, drafts[draft_id], label=f"Черновик мема ({meme['source']})")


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

    await _send_draft_preview(bot, draft_id, drafts[draft_id], label="Черновик")


# --- Команды администратора ---

@dp.message(Command("start"))
async def cmd_start(message: Message) -> None:
    if not _is_admin(message.from_user.id):
        await message.answer("⛔ Этот бот обслуживает только администратора канала.")
        return

    await message.answer(
        f"⚡ <b>Dota Pulse Bot v2 запущен!</b>\n\n"
        f"Канал: <code>{CHANNEL_ID}</code>\n"
        f"Расписание черновиков ({TIMEZONE}):\n"
        f"• <b>{NEWS_HOUR:02d}:00</b> — свежая новость с фирменной карточкой\n"
        f"• <b>{META_HOUR:02d}:00</b> — карточка меты (официальные арты Dota 2)\n"
        f"• <b>{MEME_HOUR:02d}:00</b> — свежий мем из Dota-каналов / Reddit\n"
        f"• <b>{POLL_HOUR:02d}:00</b> — нативный опрос\n\n"
        f"<b>Ручные команды:</b>\n"
        f"/news — новость с карточкой сейчас\n"
        f"/meta — карточка меты сейчас\n"
        f"/meme — найти свежий Dota-мем сейчас\n"
        f"/poll — черновик опроса сейчас\n"
        f"/status — статус бота\n"
        f"/cancel — отменить режим редактирования",
        parse_mode="HTML",
    )


@dp.message(Command("status"))
async def cmd_status(message: Message) -> None:
    if not _is_admin(message.from_user.id):
        return
    drafts = _load_drafts()
    await message.answer(
        f"✅ Бот работает в штатном режиме (v2).\n"
        f"Канал: <code>{CHANNEL_ID}</code>\n"
        f"Черновиков в ожидании: <b>{len(drafts)}</b>",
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
    await message.answer("⏳ Ищу свежую новость Dota 2 и собираю фирменную карточку...")
    await send_news_draft(bot)


@dp.message(Command("meta"))
async def cmd_meta(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    await message.answer("⏳ Загружаю статистику OpenDota и собираю карточку из официальных артов...")
    await send_meta_draft(bot)


@dp.message(Command("meme"))
async def cmd_meme(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    await message.answer("⏳ Ищу свежий Dota 2 мем в открытых каналах и на Reddit...")
    await send_meme_draft(bot)


@dp.message(Command("poll"))
async def cmd_poll(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    await send_poll_draft(bot)


# --- Приём нового текста / фото при редактировании черновика ---

@dp.message(F.photo | F.text)
async def handle_edit_input(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return

    draft_id = EDITING_DRAFT.get(message.from_user.id)
    if not draft_id:
        return

    drafts = _load_drafts()
    draft = drafts.get(draft_id)
    if not draft:
        EDITING_DRAFT.pop(message.from_user.id, None)
        await message.answer("⚠️ Этот черновик уже удалён или опубликован.")
        return

    dtype = draft["type"]

    if dtype == "poll":
        raw = (message.text or "").strip()
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if len(lines) < 3:
            await message.answer(
                "⚠️ Для опроса отправьте минимум 3 строки:\n"
                "1-я строка — вопрос\n"
                "2-я и далее — варианты ответа (от 2 до 10).\n"
                "Или /cancel для отмены."
            )
            return
        draft["question"] = lines[0][:255]
        draft["options"] = [opt[:100] for opt in lines[1:11]]

    elif dtype == "photo":
        # Можно прислать новое фото (с подписью или без) либо только новый текст подписи
        if message.photo:
            file_info = await bot.get_file(message.photo[-1].file_id)
            new_path = MEDIA_DIR / f"custom_{uuid.uuid4().hex[:8]}.jpg"
            await bot.download_file(file_info.file_path, destination=new_path)
            draft["photo_path"] = str(new_path)
            if message.caption:
                draft["caption"] = message.caption
                draft["parse_mode"] = None
        elif message.text:
            draft["caption"] = message.text
            draft["parse_mode"] = None

    elif dtype == "text":
        if message.photo:
            file_info = await bot.get_file(message.photo[-1].file_id)
            new_path = MEDIA_DIR / f"custom_{uuid.uuid4().hex[:8]}.jpg"
            await bot.download_file(file_info.file_path, destination=new_path)
            draft["type"] = "photo"
            draft["photo_path"] = str(new_path)
            draft["caption"] = message.caption or draft.get("text", "")
            draft["parse_mode"] = None
        elif message.text:
            draft["text"] = message.text
            draft["parse_mode"] = None

    drafts[draft_id] = draft
    _save_drafts(drafts)
    EDITING_DRAFT.pop(message.from_user.id, None)

    await message.answer("✅ Черновик обновлён! Вот новый вид поста:")
    await _send_draft_preview(bot, draft_id, draft, label="Обновлённый черновик")


# --- Кнопки модерации в личке ---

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

    if draft["type"] == "poll":
        hint = (
            "✏️ <b>Редактирование опроса</b>\n\n"
            "Отправьте новый опрос одним сообщением:\n"
            "• 1-я строка — вопрос\n"
            "• следующие строки — варианты ответа\n\n"
            "Для отмены нажмите /cancel"
        )
    else:
        hint = (
            "✏️ <b>Редактирование поста</b>\n\n"
            "Отправьте в ответ:\n"
            "• <b>новый текст</b> (заменит подпись, картинка останется), или\n"
            "• <b>новую картинку</b> (можно сразу с подписью).\n\n"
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
        if draft["type"] == "text":
            await bot.send_message(CHANNEL_ID, text=draft["text"], parse_mode=pm)
        elif draft["type"] == "photo":
            photo_path = Path(draft["photo_path"])
            await bot.send_photo(
                CHANNEL_ID,
                photo=FSInputFile(photo_path),
                caption=draft.get("caption", ""),
                parse_mode=pm,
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

    scheduler = AsyncIOScheduler(timezone=tz)
    scheduler.add_job(send_news_draft, CronTrigger(hour=NEWS_HOUR, minute=0, timezone=tz), args=[bot])
    scheduler.add_job(send_meta_draft, CronTrigger(hour=META_HOUR, minute=0, timezone=tz), args=[bot])
    scheduler.add_job(send_meme_draft, CronTrigger(hour=MEME_HOUR, minute=0, timezone=tz), args=[bot])
    scheduler.add_job(send_poll_draft, CronTrigger(hour=POLL_HOUR, minute=0, timezone=tz), args=[bot])
    scheduler.start()

    logger.info("Dota Pulse Bot v2 started. Channel=%s, Admin=%s, TZ=%s", CHANNEL_ID, ADMIN_ID, TIMEZONE)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
