import textwrap
import uuid
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from config import MEDIA_DIR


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


def _make_smooth_mask(w: int, h: int, radius: int, bottom_square: bool = False) -> Image.Image:
    """Создаёт сглаженную (4x supersampling) маску со скруглёнными углами без лесенок и пикселей."""
    scale = 4
    m = Image.new("L", (w * scale, h * scale), 0)
    d = ImageDraw.Draw(m)
    extra_h = radius * scale if bottom_square else 0
    d.rounded_rectangle((0, 0, w * scale, h * scale + extra_h), radius=radius * scale, fill=255)
    return m.resize((w, h), Image.Resampling.LANCZOS)


def _paste_crisp_image(
    canvas: Image.Image,
    src_path: Path,
    x: int,
    y: int,
    w: int,
    h: int,
    radius: int,
    bottom_square: bool = False,
    fade_bottom_rgb: Optional[tuple[int, int, int]] = None,
) -> Image.Image:
    """Аккуратно вписывает изображение с 4x сглаживанием углов и лёгкой резкостью."""
    pic = Image.open(src_path).convert("RGBA")
    pic = ImageOps.fit(pic, (w, h), method=Image.Resampling.LANCZOS)
    pic = pic.filter(ImageFilter.UnsharpMask(radius=1.0, percent=85, threshold=3))

    if fade_bottom_rgb:
        grad = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        gd = ImageDraw.Draw(grad)
        fade_start = int(h * 0.58)
        for py in range(fade_start, h):
            a = int(((py - fade_start) / max(1, h - fade_start)) ** 1.4 * 255)
            gd.line([(0, py), (w, py)], fill=(*fade_bottom_rgb, min(255, a)))
        pic = Image.alpha_composite(pic, grad)

    mask = _make_smooth_mask(w, h, radius=radius, bottom_square=bottom_square)
    canvas.paste(pic, (x, y), mask)
    return canvas


def _make_grid_bg(W: int = 1600, H: int = 900) -> Image.Image:
    img = Image.new("RGBA", (W, H), (11, 13, 19, 255))
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)
    for gx in range(0, W, 50):
        ov_draw.line([(gx, 0), (gx, H)], fill=(255, 255, 255, 11), width=1)
    for gy in range(0, H, 50):
        ov_draw.line([(0, gy), (W, gy)], fill=(255, 255, 255, 11), width=1)
    return Image.alpha_composite(img, overlay)


def build_meta_card(
    heroes: list[dict],
    title: str = "ТОП-3 ГЕРОЯ ДЛЯ АПА ММР",
    mode: str = "meta",
) -> Path:
    """
    Собирает брендированную 16:9 карточку Dota Pulse из официальных артов героев Dota 2.
    mode="meta" — лучшие герои патча, mode="antimeta" — худшие герои патча.
    """
    W, H = 1600, 900
    img = _make_grid_bg(W, H)
    draw = ImageDraw.Draw(img, "RGBA")

    is_anti = mode == "antimeta"
    top_bar_color = (220, 38, 38, 255)
    draw.rectangle([(0, 0), (W, 6)], fill=top_bar_color)

    font_badge = _load_font(18, bold=True)
    font_title = _load_font(52, bold=True)
    font_rank = _load_font(20, bold=True)
    font_wr = _load_font(19, bold=True)
    font_role = _load_font(15, bold=True)
    font_hero = _load_font(30, bold=True)
    font_stat = _load_font(18, bold=False)
    font_small = _load_font(15, bold=True)
    font_foot = _load_font(18, bold=True)

    badge_text = "DOTA PULSE   •   АНТИ-МЕТА ПАТЧА" if is_anti else "DOTA PULSE   •   АКТУАЛЬНАЯ МЕТА"
    _draw_rounded_rect(draw, (540, 42, 1060, 88), radius=23, fill=(239, 68, 68, 42), outline=(239, 68, 68, 165), width=2)
    draw.text((W // 2, 65), badge_text, font=font_badge, fill=(255, 255, 255, 255), anchor="mm")

    draw.text((W // 2, 138), title, font=font_title, fill=(255, 255, 255, 255), anchor="mm")

    if is_anti:
        accents = [
            ((239, 68, 68), (252, 165, 165)),
            ((249, 115, 22), (253, 186, 116)),
            ((244, 63, 94), (253, 164, 175)),
        ]
        sub_note = "Сейчас тяжело выигрывать в соло"
    else:
        accents = [
            ((34, 197, 94), (134, 239, 172)),
            ((56, 189, 248), (125, 211, 252)),
            ((192, 132, 252), (233, 213, 255)),
        ]
        sub_note = "Стабильный выбор для соло-рейтинга"

    card_w, card_h, gap = 472, 600, 34
    start_x = (W - (3 * card_w + 2 * gap)) // 2
    start_y = 200

    for idx, hero in enumerate(heroes[:3]):
        cx = start_x + idx * (card_w + gap)
        cy = start_y
        accent_rgb, accent_light = accents[idx % len(accents)]

        _draw_rounded_rect(
            draw,
            (cx, cy, cx + card_w, cy + card_h),
            radius=22,
            fill=(18, 21, 29, 255),
            outline=(255, 255, 255, 38),
            width=2,
        )

        img_h = 290
        hero_path = hero.get("image_path")
        if hero_path and Path(hero_path).exists():
            img = _paste_crisp_image(
                img,
                Path(hero_path),
                cx + 2,
                cy + 2,
                card_w - 4,
                img_h,
                radius=20,
                bottom_square=True,
                fade_bottom_rgb=(18, 21, 29),
            )
            draw = ImageDraw.Draw(img, "RGBA")

        draw.rectangle([(cx + 16, cy), (cx + card_w - 16, cy + 5)], fill=(*accent_rgb, 255))

        _draw_rounded_rect(draw, (cx + 18, cy + 18, cx + 74, cy + 56), radius=10, fill=(10, 12, 18, 215), outline=(255, 255, 255, 70), width=1)
        draw.text((cx + 46, cy + 37), f"0{idx + 1}", font=font_rank, fill=(255, 255, 255, 255), anchor="mm")

        wr_text = f"{hero['winrate']}% ПОБЕД"
        _draw_rounded_rect(draw, (cx + card_w - 168, cy + 18, cx + card_w - 18, cy + 56), radius=10, fill=(*accent_rgb, 235))
        draw.text((cx + card_w - 93, cy + 37), wr_text, font=font_wr, fill=(10, 12, 18, 255), anchor="mm")

        bx = cx + 26
        bw = card_w - 52
        ry = cy + 314
        _draw_rounded_rect(draw, (bx, ry, bx + 250, ry + 34), radius=8, fill=(*accent_rgb, 36), outline=(*accent_rgb, 110), width=1)
        draw.text((bx + 125, ry + 17), hero["role_ru"], font=font_role, fill=(*accent_light, 255), anchor="mm")

        draw.text((bx, ry + 56), hero["localized_name"].upper(), font=font_hero, fill=(255, 255, 255, 255), anchor="lm")

        picks_str = f"{hero['picks']:,}".replace(",", " ")
        draw.text((bx, ry + 114), f"Матчей на Легенда–Титан: {picks_str}", font=font_stat, fill=(185, 198, 218, 255), anchor="lm")
        draw.text((bx, ry + 146), sub_note, font=font_stat, fill=(148, 163, 184, 255), anchor="lm")

        bar_y = cy + card_h - 52
        draw.text((bx, bar_y - 20), "ВИНРЕЙТ В ПАБЛИКАХ", font=font_small, fill=(148, 163, 184, 255), anchor="lm")
        draw.text((bx + bw, bar_y - 20), wr_text, font=font_small, fill=(*accent_light, 255), anchor="rm")

        _draw_rounded_rect(draw, (bx, bar_y, bx + bw, bar_y + 12), radius=6, fill=(255, 255, 255, 28))
        pct = max(0.18, min(0.96, (hero["winrate"] - 38.0) / 22.0))
        fill_w = int(bw * pct)
        _draw_rounded_rect(draw, (bx, bar_y, bx + fill_w, bar_y + 12), radius=6, fill=(*accent_rgb, 255))

    foot_y = 842
    draw.line([(start_x, foot_y - 22), (W - start_x, foot_y - 22)], fill=(255, 255, 255, 28), width=1)
    draw.text((start_x, foot_y), "Официальные арты Dota 2  •  Статистика пабликов", font=font_foot, fill=(148, 163, 184, 255), anchor="lm")
    draw.text((W - start_x, foot_y), "⚡ Dota Pulse", font=font_foot, fill=(255, 255, 255, 255), anchor="rm")

    prefix = "antimeta" if is_anti else "meta"
    out_path = MEDIA_DIR / f"{prefix}_{uuid.uuid4().hex[:8]}.png"
    img.convert("RGB").save(out_path, format="PNG", optimize=True)
    return out_path


def build_hero_day_card(hero: dict) -> Path:
    """
    Карточка «ГЕРОЙ ДНЯ» 16:9: большой официальный арт героя слева + статистика и
    6 реальных официальных иконок предметов билда справа.
    """
    W, H = 1600, 900
    img = _make_grid_bg(W, H)
    draw = ImageDraw.Draw(img, "RGBA")

    draw.rectangle([(0, 0), (W, 7)], fill=(239, 68, 68, 255))

    font_badge = _load_font(19, bold=True)
    font_hero = _load_font(56, bold=True)
    font_role = _load_font(18, bold=True)
    font_stat_big = _load_font(38, bold=True)
    font_stat_lbl = _load_font(16, bold=True)
    font_sec = _load_font(22, bold=True)
    font_item = _load_font(15, bold=True)
    font_foot = _load_font(18, bold=True)

    # Верхний бейдж
    _draw_rounded_rect(draw, (64, 42, 430, 90), radius=14, fill=(239, 68, 68, 45), outline=(239, 68, 68, 175), width=2)
    draw.text((247, 66), "⚔️ ГЕРОЙ ДНЯ  •  DOTA PULSE", font=font_badge, fill=(255, 255, 255, 255), anchor="mm")

    # Левая панель — официальный арт героя в чётком масштабе без замыливания
    lx, ly, lw, lh = 64, 124, 620, 665
    _draw_rounded_rect(draw, (lx, ly, lx + lw, ly + lh), radius=24, fill=(18, 21, 29, 255), outline=(255, 255, 255, 42), width=2)

    hero_path = hero.get("image_path")
    if hero_path and Path(hero_path).exists():
        img = _paste_crisp_image(
            img,
            Path(hero_path),
            lx + 2,
            ly + 2,
            lw - 4,
            385,
            radius=22,
            bottom_square=True,
            fade_bottom_rgb=(18, 21, 29),
        )
        draw = ImageDraw.Draw(img, "RGBA")

    # Плашка роли и имя героя под артом
    _draw_rounded_rect(draw, (lx + 32, ly + 420, lx + 340, ly + 458), radius=10, fill=(34, 197, 94, 38), outline=(34, 197, 94, 130), width=1)
    draw.text((lx + 186, ly + 439), hero["role_ru"], font=font_role, fill=(134, 239, 172, 255), anchor="mm")
    draw.text((lx + 32, ly + 516), hero["localized_name"].upper(), font=font_hero, fill=(255, 255, 255, 255), anchor="lm")
    draw.text((lx + 32, ly + 586), "Официальная статистика рангов Легенда–Титан", font=_load_font(18, bold=False), fill=(148, 163, 184, 255), anchor="lm")
    draw.text((lx + 32, ly + 620), "Только финальные предметы актуального билда", font=_load_font(16, bold=False), fill=(100, 116, 139, 255), anchor="lm")

    # Правая панель — статы + иконки предметов
    rx = 720
    rw = W - rx - 64

    # Два блока статистики сверху
    box_w = (rw - 24) // 2
    _draw_rounded_rect(draw, (rx, ly, rx + box_w, ly + 145), radius=20, fill=(18, 21, 29, 255), outline=(34, 197, 94, 90), width=2)
    draw.text((rx + 28, ly + 42), "ВИНРЕЙТ", font=font_stat_lbl, fill=(148, 163, 184, 255), anchor="lm")
    draw.text((rx + 28, ly + 96), f"{hero['winrate']}% ПОБЕД", font=font_stat_big, fill=(74, 222, 128, 255), anchor="lm")

    bx2 = rx + box_w + 24
    _draw_rounded_rect(draw, (bx2, ly, bx2 + box_w, ly + 145), radius=20, fill=(18, 21, 29, 255), outline=(56, 189, 248, 90), width=2)
    draw.text((bx2 + 28, ly + 42), "МАТЧЕЙ В ПАТЧЕ", font=font_stat_lbl, fill=(148, 163, 184, 255), anchor="lm")
    picks_str = f"{hero['picks']:,}".replace(",", " ")
    draw.text((bx2 + 28, ly + 96), picks_str, font=font_stat_big, fill=(125, 211, 252, 255), anchor="lm")

    # Блок билда (6 предметов в сетке 3x2)
    by = ly + 175
    bh = lh - 175
    _draw_rounded_rect(draw, (rx, by, rx + rw, by + bh), radius=22, fill=(18, 21, 29, 255), outline=(255, 255, 255, 38), width=2)
    draw.text((rx + 30, by + 40), "РАБОЧИЙ БИЛД (ПОПУЛЯРНЫЕ ПРЕДМЕТЫ)", font=font_sec, fill=(255, 255, 255, 255), anchor="lm")

    items = hero.get("items") or []
    cell_w = (rw - 60 - 36) // 3
    cell_h = 180
    for idx, item in enumerate(items[:6]):
        col = idx % 3
        row = idx // 3
        ix = rx + 30 + col * (cell_w + 18)
        iy = by + 84 + row * (cell_h + 18)
        _draw_rounded_rect(draw, (ix, iy, ix + cell_w, iy + cell_h), radius=16, fill=(26, 30, 42, 255), outline=(255, 255, 255, 30), width=1)

        icon_path = item.get("icon_path")
        if icon_path and Path(icon_path).exists():
            iw, ih = 104, 76
            ix_pos = ix + (cell_w - iw) // 2
            iy_pos = iy + 26
            _draw_rounded_rect(draw, (ix_pos - 2, iy_pos - 2, ix_pos + iw + 2, iy_pos + ih + 2), radius=12, outline=(255, 255, 255, 55), width=2)
            img = _paste_crisp_image(img, Path(icon_path), ix_pos, iy_pos, iw, ih, radius=10)
            draw = ImageDraw.Draw(img, "RGBA")

        iname = item.get("dname", "")
        if len(iname) > 19:
            iname = iname[:17] + "…"
        draw.text((ix + cell_w // 2, iy + 144), iname, font=font_item, fill=(226, 232, 240, 255), anchor="mm")

    # Футер
    foot_y = 842
    draw.line([(64, foot_y - 22), (W - 64, foot_y - 22)], fill=(255, 255, 255, 28), width=1)
    draw.text((64, foot_y), "Официальные ассеты Dota 2  •  Актуальная сборка", font=font_foot, fill=(148, 163, 184, 255), anchor="lm")
    draw.text((W - 64, foot_y), "⚡ Dota Pulse", font=font_foot, fill=(255, 255, 255, 255), anchor="rm")

    out_path = MEDIA_DIR / f"hero_day_{uuid.uuid4().hex[:8]}.png"
    img.convert("RGB").save(out_path, format="PNG", optimize=True)
    return out_path


def build_news_card(
    headline: str,
    tag: str = "КИБЕРСПОРТ",
    bg_image_path: Optional[Path] = None,
) -> Path:
    """
    Собирает фирменную новостную карточку 16:9 Dota Pulse на базе реального фото новости.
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

    grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(grad)
    if has_bg:
        for y in range(H):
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

    draw.rectangle([(0, 0), (W, 7)], fill=(239, 68, 68, 255))

    font_brand = _load_font(22, bold=True)
    font_tag = _load_font(18, bold=True)
    font_headline = _load_font(52, bold=True)
    font_foot = _load_font(20, bold=True)

    _draw_rounded_rect(draw, (64, 48, 355, 98), radius=12, fill=(14, 16, 24, 215), outline=(239, 68, 68, 190), width=2)
    draw.text((209, 73), "⚡ DOTA PULSE", font=font_brand, fill=(255, 255, 255, 255), anchor="mm")

    _draw_rounded_rect(draw, (375, 48, 615, 98), radius=12, fill=(239, 68, 68, 230))
    draw.text((495, 73), tag.upper(), font=font_tag, fill=(255, 255, 255, 255), anchor="mm")

    clean_title = headline.strip()
    if len(clean_title) > 120:
        clean_title = clean_title[:117].rstrip() + "..."
    lines = textwrap.wrap(clean_title, width=36)[:3]

    line_h = 66
    block_h = len(lines) * line_h
    text_top = H - 110 - block_h

    draw.rectangle([(64, text_top + 6), (74, text_top + block_h - 6)], fill=(239, 68, 68, 255))

    for i, line in enumerate(lines):
        ly = text_top + i * line_h
        draw.text((100, ly + 3), line, font=font_headline, fill=(0, 0, 0, 180), anchor="la")
        draw.text((98, ly), line, font=font_headline, fill=(255, 255, 255, 255), anchor="la")

    draw.line([(64, H - 72), (W - 64, H - 72)], fill=(255, 255, 255, 45), width=1)
    draw.text((64, H - 42), "Новости Dota 2 и киберспорта", font=font_foot, fill=(203, 213, 225, 255), anchor="lm")
    draw.text((W - 64, H - 42), "⚡ Dota Pulse", font=font_foot, fill=(255, 255, 255, 255), anchor="rm")

    out_path = MEDIA_DIR / f"news_card_{uuid.uuid4().hex[:8]}.png"
    img.convert("RGB").save(out_path, format="PNG", optimize=True)
    return out_path


def build_matches_card(
    matches: list[dict],
    bg_image_path: Optional[Path] = None,
) -> Path:
    """
    Собирает киберспортивную карточку-табло 16:9 со счётом последних 4 про-матчей,
    подсветкой победителей и реальным кадром-обложкой хайлайта на фоне.
    """
    W, H = 1600, 900
    img = _make_grid_bg(W, H)

    if bg_image_path and Path(bg_image_path).exists():
        try:
            bg = Image.open(bg_image_path).convert("RGBA")
            bg = ImageOps.fit(bg, (W, H), method=Image.Resampling.LANCZOS)
            # Затемняем фон, чтобы табло читалось идеально
            dark = Image.new("RGBA", (W, H), (10, 12, 18, 205))
            img = Image.alpha_composite(bg, dark)
        except Exception:
            pass

    draw = ImageDraw.Draw(img, "RGBA")
    draw.rectangle([(0, 0), (W, 7)], fill=(239, 68, 68, 255))

    font_brand = _load_font(20, bold=True)
    font_tag = _load_font(17, bold=True)
    font_title = _load_font(46, bold=True)
    font_team = _load_font(30, bold=True)
    font_score = _load_font(34, bold=True)
    font_league = _load_font(16, bold=False)
    font_dur = _load_font(15, bold=True)
    font_foot = _load_font(18, bold=True)

    # Шапка
    _draw_rounded_rect(draw, (64, 38, 330, 84), radius=12, fill=(14, 16, 24, 225), outline=(239, 68, 68, 190), width=2)
    draw.text((197, 61), "⚡ DOTA PULSE", font=font_brand, fill=(255, 255, 255, 255), anchor="mm")

    _draw_rounded_rect(draw, (348, 38, 625, 84), radius=12, fill=(239, 68, 68, 230))
    draw.text((486, 61), "ПРО-СЦЕНА • ИТОГИ", font=font_tag, fill=(255, 255, 255, 255), anchor="mm")

    draw.text((64, 134), "СВЕЖИЕ РЕЗУЛЬТАТЫ МАТЧЕЙ", font=font_title, fill=(255, 255, 255, 255), anchor="lm")

    # 4 строки-карточки матчей
    row_x = 64
    row_w = W - 128
    row_h = 136
    row_gap = 20
    start_y = 186

    for idx, m in enumerate(matches[:4]):
        ry = start_y + idx * (row_h + row_gap)
        is_rad_win = m["winner"] == m["radiant"]

        _draw_rounded_rect(
            draw,
            (row_x, ry, row_x + row_w, ry + row_h),
            radius=18,
            fill=(16, 19, 28, 232),
            outline=(255, 255, 255, 42),
            width=2,
        )

        # Цветной индикатор победителя слева или справа
        if is_rad_win:
            draw.rectangle([(row_x, ry + 16), (row_x + 6, ry + row_h - 16)], fill=(34, 197, 94, 255))
        else:
            draw.rectangle([(row_x + row_w - 6, ry + 16), (row_x + row_w, ry + row_h - 16)], fill=(34, 197, 94, 255))

        # Центральный блок счёта
        cx = W // 2
        score_w = 210
        _draw_rounded_rect(
            draw,
            (cx - score_w // 2, ry + 20, cx + score_w // 2, ry + 84),
            radius=14,
            fill=(239, 68, 68, 38),
            outline=(239, 68, 68, 150),
            width=2,
        )
        score_str = f"{m['radiant_score']}  :  {m['dire_score']}"
        draw.text((cx, ry + 52), score_str, font=font_score, fill=(255, 255, 255, 255), anchor="mm")

        # Турнир + длительность под счётом
        league = m.get("league", "")
        if len(league) > 46:
            league = league[:44] + "…"
        sub_txt = f"{league}   •   {m.get('duration_min', 0)} МИН"
        draw.text((cx, ry + 109), sub_txt, font=font_league, fill=(148, 163, 184, 255), anchor="mm")

        # Левая команда (Radiant)
        rad_name = m["radiant"][:22]
        rad_color = (74, 222, 128, 255) if is_rad_win else (215, 222, 235, 255)
        rad_label = f"WIN  •  {rad_name}" if is_rad_win else rad_name
        draw.text((cx - score_w // 2 - 36, ry + 52), rad_label, font=font_team, fill=rad_color, anchor="rm")

        # Правая команда (Dire)
        dire_name = m["dire"][:22]
        dire_color = (74, 222, 128, 255) if not is_rad_win else (215, 222, 235, 255)
        dire_label = f"{dire_name}  •  WIN" if not is_rad_win else dire_name
        draw.text((cx + score_w // 2 + 36, ry + 52), dire_label, font=font_team, fill=dire_color, anchor="lm")

    # Футер
    foot_y = 846
    draw.line([(64, foot_y - 22), (W - 64, foot_y - 22)], fill=(255, 255, 255, 38), width=1)
    draw.text((64, foot_y), "Актуальная статистика про-сцены Dota 2", font=font_foot, fill=(180, 192, 210, 255), anchor="lm")
    draw.text((W - 64, foot_y), "⚡ Dota Pulse", font=font_foot, fill=(255, 255, 255, 255), anchor="rm")

    out_path = MEDIA_DIR / f"matches_card_{uuid.uuid4().hex[:8]}.png"
    img.convert("RGB").save(out_path, format="PNG", optimize=True)
    return out_path
