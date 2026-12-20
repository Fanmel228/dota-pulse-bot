import textwrap
import uuid
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont, ImageOps

from config import DATA_DIR, MEDIA_DIR


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _draw_rounded_rect(draw: ImageDraw.ImageDraw, xy, radius: int, fill=None, outline=None, width: int = 1):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def build_meta_card(heroes: list[dict], title: str = "ТОП-3 ГЕРОЯ ДЛЯ АПА ММР") -> Path:
    """
    Собирает брендированную 16:9 карточку Dota Pulse из официальных артов героев Dota 2
    (без ИИ-генерации).
    """
    W, H = 1600, 900
    img = Image.new("RGBA", (W, H), (11, 13, 19, 255))
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)

    # Тонкая едва заметная сетка на фоне
    for gx in range(0, W, 50):
        ov_draw.line([(gx, 0), (gx, H)], fill=(255, 255, 255, 11), width=1)
    for gy in range(0, H, 50):
        ov_draw.line([(0, gy), (W, gy)], fill=(255, 255, 255, 11), width=1)

    img = Image.alpha_composite(img, overlay)
    draw = ImageDraw.Draw(img, "RGBA")

    # Красная верхняя полоса
    draw.rectangle([(0, 0), (W, 6)], fill=(239, 68, 68, 255))

    font_badge = _load_font(18, bold=True)
    font_title = _load_font(54, bold=True)
    font_rank = _load_font(20, bold=True)
    font_wr = _load_font(20, bold=True)
    font_role = _load_font(15, bold=True)
    font_hero = _load_font(31, bold=True)
    font_stat = _load_font(18, bold=False)
    font_small = _load_font(15, bold=True)
    font_foot = _load_font(18, bold=True)

    # Верхний бейдж
    _draw_rounded_rect(draw, (560, 42, 1040, 88), radius=23, fill=(239, 68, 68, 42), outline=(239, 68, 68, 160), width=2)
    draw.text((W // 2, 65), "DOTA PULSE   •   АКТУАЛЬНАЯ МЕТА", font=font_badge, fill=(255, 255, 255, 255), anchor="mm")

    # Заголовок
    draw.text((W // 2, 138), title, font=font_title, fill=(255, 255, 255, 255), anchor="mm")

    accents = [
        ((34, 197, 94), (134, 239, 172)),
        ((56, 189, 248), (125, 211, 252)),
        ((192, 132, 252), (233, 213, 255)),
    ]

    card_w, card_h, gap = 472, 600, 34
    start_x = (W - (3 * card_w + 2 * gap)) // 2
    start_y = 200

    for idx, hero in enumerate(heroes[:3]):
        cx = start_x + idx * (card_w + gap)
        cy = start_y
        accent_rgb, accent_light = accents[idx % len(accents)]

        # Основа карточки
        _draw_rounded_rect(
            draw,
            (cx, cy, cx + card_w, cy + card_h),
            radius=22,
            fill=(18, 21, 29, 255),
            outline=(255, 255, 255, 38),
            width=2,
        )

        # Официальный арт героя (верх карточки)
        img_h = 290
        hero_path = hero.get("image_path")
        if hero_path and Path(hero_path).exists():
            h_img = Image.open(hero_path).convert("RGBA")
            h_img = ImageOps.fit(h_img, (card_w - 4, img_h), method=Image.Resampling.LANCZOS)

            mask = Image.new("L", (card_w - 4, img_h), 0)
            m_draw = ImageDraw.Draw(mask)
            m_draw.rounded_rectangle((0, 0, card_w - 4, img_h + 24), radius=20, fill=255)
            img.paste(h_img, (cx + 2, cy + 2), mask)
            draw = ImageDraw.Draw(img, "RGBA")

        # Цветная полоска сверху карточки
        draw.rectangle([(cx + 16, cy), (cx + card_w - 16, cy + 5)], fill=(*accent_rgb, 255))

        # Бейдж номера (01, 02, 03)
        _draw_rounded_rect(draw, (cx + 18, cy + 18, cx + 74, cy + 56), radius=10, fill=(10, 12, 18, 215), outline=(255, 255, 255, 70), width=1)
        draw.text((cx + 46, cy + 37), f"0{idx + 1}", font=font_rank, fill=(255, 255, 255, 255), anchor="mm")

        # Бейдж винрейта
        wr_text = f"{hero['winrate']}% ПОБЕД"
        _draw_rounded_rect(draw, (cx + card_w - 168, cy + 18, cx + card_w - 18, cy + 56), radius=10, fill=(*accent_rgb, 235))
        draw.text((cx + card_w - 93, cy + 37), wr_text, font=font_wr, fill=(10, 12, 18, 255), anchor="mm")

        # Роль
        bx = cx + 26
        bw = card_w - 52
        ry = cy + 314
        _draw_rounded_rect(draw, (bx, ry, bx + 245, ry + 34), radius=8, fill=(*accent_rgb, 36), outline=(*accent_rgb, 110), width=1)
        draw.text((bx + 122, ry + 17), hero["role_ru"], font=font_role, fill=(*accent_light, 255), anchor="mm")

        # Имя героя
        draw.text((bx, ry + 56), hero["localized_name"].upper(), font=font_hero, fill=(255, 255, 255, 255), anchor="lm")

        # Статистика матчей
        picks_str = f"{hero['picks']:,}".replace(",", " ")
        draw.text((bx, ry + 114), f"Матчей на Легенда–Титан: {picks_str}", font=font_stat, fill=(185, 198, 218, 255), anchor="lm")
        draw.text((bx, ry + 146), "Стабильный выбор для соло-рейтинга", font=font_stat, fill=(148, 163, 184, 255), anchor="lm")

        # Прогресс-бар винрейта
        bar_y = cy + card_h - 52
        draw.text((bx, bar_y - 20), "ВИНРЕЙТ В ПАБЛИКАХ", font=font_small, fill=(148, 163, 184, 255), anchor="lm")
        draw.text((bx + bw, bar_y - 20), wr_text, font=font_small, fill=(*accent_light, 255), anchor="rm")

        _draw_rounded_rect(draw, (bx, bar_y, bx + bw, bar_y + 12), radius=6, fill=(255, 255, 255, 28))
        pct = max(0.25, min(0.96, (hero["winrate"] - 45.0) / 17.0))
        fill_w = int(bw * pct)
        _draw_rounded_rect(draw, (bx, bar_y, bx + fill_w, bar_y + 12), radius=6, fill=(*accent_rgb, 255))

    # Футер
    foot_y = 842
    draw.line([(start_x, foot_y - 22), (W - start_x, foot_y - 22)], fill=(255, 255, 255, 28), width=1)
    draw.text((start_x, foot_y), "Официальные арты Dota 2  •  Данные OpenDota", font=font_foot, fill=(148, 163, 184, 255), anchor="lm")
    draw.text((W - start_x, foot_y), "@dotapulse_news", font=font_foot, fill=(255, 255, 255, 255), anchor="rm")

    out_path = MEDIA_DIR / f"meta_{uuid.uuid4().hex[:8]}.png"
    img.convert("RGB").save(out_path, format="PNG", optimize=True)
    return out_path


def build_news_card(
    headline: str,
    tag: str = "КИБЕРСПОРТ",
    bg_image_path: Optional[Path] = None,
) -> Path:
    """
    Собирает фирменную новостную карточку 16:9 Dota Pulse на базе реального фото новости
    (или тёмного киберспортивного фона, если у новости нет картинки).
    """
    W, H = 1600, 900
    img = Image.new("RGBA", (W, H), (12, 14, 20, 255))

    has_bg = False
    if bg_image_path and Path(bg_image_path).exists():
        try:
            bg = Image.open(bg_image_path).convert("RGBA")
            bg = ImageOps.fit(bg, (W, H), method=Image.Resampling.LANCZOS)
            img.paste(bg, (0, 0))
            has_bg = True
        except Exception:
            has_bg = False

    # Градиентное затемнение поверх фото, чтобы текст всегда был идеально читаемым
    grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(grad)
    if has_bg:
        for y in range(H):
            # Сверху лёгкое затемнение, снизу плотный градиент под заголовок
            if y < 260:
                alpha = int(125 - (y / 260) * 55)
            else:
                progress = (y - 260) / (H - 260)
                alpha = int(70 + (progress ** 1.35) * 180)
            g_draw.line([(0, y), (W, y)], fill=(10, 12, 18, min(245, alpha)))
    else:
        for gx in range(0, W, 50):
            g_draw.line([(gx, 0), (gx, H)], fill=(255, 255, 255, 11), width=1)
        for gy in range(0, H, 50):
            g_draw.line([(0, gy), (W, gy)], fill=(255, 255, 255, 11), width=1)

    img = Image.alpha_composite(img, grad)
    draw = ImageDraw.Draw(img, "RGBA")

    # Красная верхняя полоса и левый вертикальный акцент
    draw.rectangle([(0, 0), (W, 7)], fill=(239, 68, 68, 255))

    font_brand = _load_font(22, bold=True)
    font_tag = _load_font(18, bold=True)
    font_headline = _load_font(52, bold=True)
    font_foot = _load_font(20, bold=True)

    # Верхняя плашка бренда
    _draw_rounded_rect(draw, (64, 48, 355, 98), radius=12, fill=(14, 16, 24, 215), outline=(239, 68, 68, 190), width=2)
    draw.text((209, 73), "⚡ DOTA PULSE", font=font_brand, fill=(255, 255, 255, 255), anchor="mm")

    # Плашка рубрики
    _draw_rounded_rect(draw, (375, 48, 595, 98), radius=12, fill=(239, 68, 68, 230))
    draw.text((485, 73), tag.upper(), font=font_tag, fill=(255, 255, 255, 255), anchor="mm")

    # Заголовок новости (перенос на 2–3 строки)
    clean_title = headline.strip()
    if len(clean_title) > 120:
        clean_title = clean_title[:117].rstrip() + "..."
    lines = textwrap.wrap(clean_title, width=36)[:3]

    line_h = 66
    block_h = len(lines) * line_h
    text_top = H - 110 - block_h

    # Вертикальная красная линия слева от заголовка
    draw.rectangle([(64, text_top + 6), (74, text_top + block_h - 6)], fill=(239, 68, 68, 255))

    for i, line in enumerate(lines):
        ly = text_top + i * line_h
        # Лёгкая тень текста
        draw.text((100, ly + 3), line, font=font_headline, fill=(0, 0, 0, 180), anchor="la")
        draw.text((98, ly), line, font=font_headline, fill=(255, 255, 255, 255), anchor="la")

    # Футер
    draw.line([(64, H - 72), (W - 64, H - 72)], fill=(255, 255, 255, 45), width=1)
    draw.text((64, H - 42), "Новости Dota 2 и киберспорта", font=font_foot, fill=(203, 213, 225, 255), anchor="lm")
    draw.text((W - 64, H - 42), "@dotapulse_news", font=font_foot, fill=(255, 255, 255, 255), anchor="rm")

    out_path = MEDIA_DIR / f"news_card_{uuid.uuid4().hex[:8]}.png"
    img.convert("RGB").save(out_path, format="PNG", optimize=True)
    return out_path
