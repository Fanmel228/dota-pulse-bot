from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

from config import DATA_DIR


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
    draw = ImageDraw.Draw(img)

    # Тонкая сетка на фоне
    for gx in range(0, W, 50):
        draw.line([(gx, 0), (gx, H)], fill=(255, 255, 255, 10), width=1)
    for gy in range(0, H, 50):
        draw.line([(0, gy), (W, gy)], fill=(255, 255, 255, 10), width=1)

    # Красная верхняя полоса
    draw.rectangle([(0, 0), (W, 6)], fill=(239, 68, 68, 255))

    font_badge = _load_font(18, bold=True)
    font_title = _load_font(54, bold=True)
    font_rank = _load_font(20, bold=True)
    font_wr = _load_font(20, bold=True)
    font_role = _load_font(16, bold=True)
    font_hero = _load_font(32, bold=True)
    font_stat = _load_font(18, bold=False)
    font_small = _load_font(15, bold=True)
    font_foot = _load_font(18, bold=True)

    # Верхний бейдж
    _draw_rounded_rect(draw, (570, 42, 1030, 88), radius=23, fill=(239, 68, 68, 42), outline=(239, 68, 68, 150), width=2)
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
            outline=(255, 255, 255, 35),
            width=2,
        )

        # Официальный арт героя (верх карточки)
        img_h = 290
        hero_path = hero.get("image_path")
        if hero_path and Path(hero_path).exists():
            h_img = Image.open(hero_path).convert("RGBA")
            h_img = h_img.resize((card_w - 4, img_h), Image.Resampling.LANCZOS)

            # Маска с закруглёнными верхними углами
            mask = Image.new("L", (card_w - 4, img_h), 0)
            m_draw = ImageDraw.Draw(mask)
            m_draw.rounded_rectangle((0, 0, card_w - 4, img_h + 24), radius=20, fill=255)
            img.paste(h_img, (cx + 2, cy + 2), mask)

        # Цветная полоска сверху карточки
        draw.rectangle([(cx + 16, cy), (cx + card_w - 16, cy + 5)], fill=(*accent_rgb, 255))

        # Бейдж номера (01, 02, 03)
        _draw_rounded_rect(draw, (cx + 18, cy + 18, cx + 74, cy + 56), radius=10, fill=(10, 12, 18, 215), outline=(255, 255, 255, 70), width=1)
        draw.text((cx + 46, cy + 37), f"0{idx + 1}", font=font_rank, fill=(255, 255, 255, 255), anchor="mm")

        # Бейдж винрейта
        wr_text = f"{hero['winrate']}% WR"
        _draw_rounded_rect(draw, (cx + card_w - 134, cy + 18, cx + card_w - 18, cy + 56), radius=10, fill=(*accent_rgb, 235))
        draw.text((cx + card_w - 76, cy + 37), wr_text, font=font_wr, fill=(10, 12, 18, 255), anchor="mm")

        # Роль
        bx = cx + 26
        bw = card_w - 52
        ry = cy + 314
        _draw_rounded_rect(draw, (bx, ry, bx + 220, ry + 34), radius=8, fill=(*accent_rgb, 36), outline=(*accent_rgb, 110), width=1)
        draw.text((bx + 110, ry + 17), hero["role_ru"], font=font_role, fill=(*accent_light, 255), anchor="mm")

        # Имя героя
        draw.text((bx, ry + 54), hero["localized_name"].upper(), font=font_hero, fill=(255, 255, 255, 255), anchor="lm")

        # Статистика матчей
        picks_str = f"{hero['picks']:,}".replace(",", " ")
        draw.text((bx, ry + 112), f"Матчей на Legend–Immortal: {picks_str}", font=font_stat, fill=(185, 198, 218, 255), anchor="lm")
        draw.text((bx, ry + 144), "Стабильный выбор для соло-рейтинга", font=font_stat, fill=(148, 163, 184, 255), anchor="lm")

        # Прогресс-бар винрейта
        bar_y = cy + card_h - 52
        draw.text((bx, bar_y - 20), "ВИНРЕЙТ В ПАБЛИКАХ", font=font_small, fill=(148, 163, 184, 255), anchor="lm")
        draw.text((bx + bw, bar_y - 20), wr_text, font=font_small, fill=(*accent_light, 255), anchor="rm")

        _draw_rounded_rect(draw, (bx, bar_y, bx + bw, bar_y + 12), radius=6, fill=(255, 255, 255, 28))
        # Нормализуем шкалу (45% -> 62%)
        pct = max(0.25, min(0.96, (hero["winrate"] - 45.0) / 17.0))
        fill_w = int(bw * pct)
        _draw_rounded_rect(draw, (bx, bar_y, bx + fill_w, bar_y + 12), radius=6, fill=(*accent_rgb, 255))

    # Футер
    foot_y = 842
    draw.line([(start_x, foot_y - 22), (W - start_x, foot_y - 22)], fill=(255, 255, 255, 28), width=1)
    draw.text((start_x, foot_y), "Официальные арты Dota 2  •  Данные OpenDota", font=font_foot, fill=(148, 163, 184, 255), anchor="lm")
    draw.text((W - start_x, foot_y), "@dotapulse_news", font=font_foot, fill=(255, 255, 255, 255), anchor="rm")

    out_path = DATA_DIR / "latest_meta_card.png"
    img.convert("RGB").save(out_path, format="PNG", optimize=True)
    return out_path
