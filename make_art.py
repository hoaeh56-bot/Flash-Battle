"""Генератор оригинальной графики Flash Battle (кейсы, предметы, баннеры).
Запуск: python tools/make_art.py   (нужен Pillow). Готовые картинки уже лежат в assets/."""
import math
import os
import random
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import game  # noqa: E402

ASSETS = os.path.join(ROOT, "assets")
FONT = os.path.join(ROOT, "tools", "DejaVuSans-Bold.ttf")
S = 2  # суперсэмплинг

# main, light, dark, bg
PAL = {
    "sun": ("#ffc933", "#fff1b0", "#a8700a", "#2a1c05"),
    "mint": ("#2ee6b8", "#bdfbea", "#0c7a62", "#05231f"),
    "blue": ("#3b82f6", "#bcd6ff", "#1b4aa8", "#081a38"),
    "green": ("#3ddc84", "#c2ffd8", "#14733f", "#07220f"),
    "magenta": ("#ff3cf0", "#ffc9fb", "#8a1182", "#240826"),
    "lava": ("#ff6a1a", "#ffd2a8", "#a3260a", "#2a0b05"),
    "cyan": ("#22d3ee", "#c4f6ff", "#0e7490", "#04202a"),
    "lime": ("#a3e635", "#e9ffb8", "#4d7c0f", "#142205"),
    "violet": ("#8b5cf6", "#d9ccff", "#4c1d95", "#14082e"),
    "crimson": ("#f43f5e", "#ffc2cc", "#9f1239", "#2b0610"),
    "teal": ("#14f1c3", "#c0fff0", "#0f766e", "#041f1c"),
    "gold": ("#ffb800", "#fff0a6", "#a16207", "#2b1d02"),
}
RCOL = {"common": "#9aa4b2", "rare": "#3b82f6", "epic": "#a855f7",
        "legend": "#f59e0b", "mythic": "#ef4444"}
SPARK = {"common": 3, "rare": 6, "epic": 10, "legend": 16, "mythic": 24}


def rgb(h, a=255):
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def font(size):
    return ImageFont.truetype(FONT, size)


def radial(size, inner, outer, power=1.0):
    w, h = size
    g = Image.radial_gradient("L").resize((w, h), Image.BICUBIC)  # 0 в центре, 255 по краям
    if power != 1.0:
        g = g.point(lambda v: int(255 * (v / 255) ** power))
    return Image.composite(Image.new("RGB", size, tuple(outer[:3])),
                           Image.new("RGB", size, tuple(inner[:3])), g)


def glow_of(layer, color, radius, strength=1.0):
    a = layer.split()[3].filter(ImageFilter.GaussianBlur(radius))
    a = a.point(lambda v: min(255, int(v * strength)))
    out = Image.new("RGBA", layer.size, color)
    out.putalpha(a)
    return out


def sparkle(d, x, y, r, color):
    pts = [(x, y - r), (x + r * 0.22, y - r * 0.22), (x + r, y), (x + r * 0.22, y + r * 0.22),
           (x, y + r), (x - r * 0.22, y + r * 0.22), (x - r, y), (x - r * 0.22, y - r * 0.22)]
    d.polygon(pts, fill=color)


# ---------------- формы (логические координаты 0..1000) ----------------
def draw_shape(shape, size, pal):
    m, l, k = rgb(pal[0]), rgb(pal[1]), rgb(pal[2])
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    q = size / 1000.0
    ow = max(2, int(7 * q))

    def P(pts):
        return [(x * q, y * q) for x, y in pts]

    def box(x0, y0, x1, y1):
        return [x0 * q, y0 * q, x1 * q, y1 * q]

    if shape == "gem":
        d.polygon(P([(380, 260), (620, 260), (720, 400), (280, 400)]), fill=l, outline=k, width=ow)
        d.polygon(P([(280, 400), (500, 400), (500, 790)]), fill=m, outline=k, width=ow)
        d.polygon(P([(500, 400), (720, 400), (500, 790)]), fill=k, outline=k, width=ow)
        d.polygon(P([(430, 280), (500, 280), (470, 390), (390, 390)]), fill=rgb(pal[1], 160))
    elif shape == "sword":
        d.polygon(P([(480, 120), (520, 120), (545, 560), (500, 610), (455, 560)]), fill=l, outline=k, width=ow)
        d.polygon(P([(500, 130), (520, 130), (545, 560), (500, 610)]), fill=rgb(pal[1], 110))
        d.rounded_rectangle(box(370, 590, 630, 640), radius=int(20 * q), fill=m, outline=k, width=ow)
        d.rectangle(box(482, 640, 518, 790), fill=k)
        d.ellipse(box(462, 780, 538, 850), fill=m, outline=k, width=ow)
        layer = layer.rotate(35, resample=Image.BICUBIC)
    elif shape == "shield":
        d.polygon(P([(260, 230), (740, 230), (740, 520), (500, 830), (260, 520)]), fill=m, outline=k, width=ow * 2)
        d.polygon(P([(320, 290), (680, 290), (680, 510), (500, 740), (320, 510)]), fill=k)
        d.polygon(P([(480, 330), (520, 330), (520, 650), (480, 650)]), fill=l)
        d.polygon(P([(370, 420), (630, 420), (630, 460), (370, 460)]), fill=l)
    elif shape == "crown":
        d.polygon(P([(240, 700), (240, 360), (380, 520), (500, 320), (620, 520), (760, 360), (760, 700)]),
                  fill=m, outline=k, width=ow * 2)
        d.rounded_rectangle(box(240, 690, 760, 770), radius=int(18 * q), fill=k, outline=m, width=ow)
        for cx, cy in ((240, 360), (500, 320), (760, 360)):
            d.ellipse(box(cx - 34, cy - 34, cx + 34, cy + 34), fill=l, outline=k, width=ow)
        d.ellipse(box(470, 705, 530, 755), fill=l)
    elif shape == "ring":
        d.ellipse(box(290, 420, 710, 840), outline=m, width=int(70 * q))
        d.arc(box(300, 430, 700, 830), 200, 300, fill=l, width=int(22 * q))
        d.polygon(P([(500, 220), (590, 320), (500, 440), (410, 320)]), fill=l, outline=k, width=ow)
        d.polygon(P([(500, 220), (590, 320), (500, 320)]), fill=rgb(pal[1], 150))
    elif shape == "orb":
        d.ellipse(box(270, 270, 730, 730), fill=k, outline=k, width=ow)
        d.ellipse(box(290, 285, 700, 700), fill=m)
        d.ellipse(box(360, 345, 500, 450), fill=rgb(pal[1], 190))
        d.ellipse(box(400, 380, 440, 410), fill=(255, 255, 255, 230))
    elif shape == "star":
        pts, pts2 = [], []
        for i in range(10):
            a = -math.pi / 2 + i * math.pi / 5
            r1 = 280 if i % 2 == 0 else 120
            r2 = 150 if i % 2 == 0 else 62
            pts.append((500 + r1 * math.cos(a), 530 + r1 * math.sin(a)))
            pts2.append((500 + r2 * math.cos(a), 530 + r2 * math.sin(a)))
        d.polygon(P(pts), fill=m, outline=k, width=ow * 2)
        d.polygon(P(pts2), fill=rgb(pal[1], 190))
    elif shape == "potion":
        d.ellipse(box(290, 420, 710, 840), fill=m, outline=l, width=ow * 2)
        d.ellipse(box(330, 560, 670, 820), fill=rgb(pal[2], 140))
        d.rectangle(box(430, 250, 570, 480), fill=rgb(pal[1], 200), outline=l, width=ow)
        d.rounded_rectangle(box(410, 190, 590, 270), radius=int(14 * q), fill=k)
        for bx, by, br in ((420, 600, 24), (540, 540, 16), (590, 680, 20)):
            d.ellipse(box(bx - br, by - br, bx + br, by + br), fill=rgb(pal[1], 190))
    elif shape == "key":
        d.ellipse(box(350, 160, 650, 460), outline=m, width=int(64 * q))
        d.rectangle(box(468, 440, 532, 840), fill=m, outline=k, width=ow)
        d.rectangle(box(532, 660, 640, 720), fill=m, outline=k, width=ow)
        d.rectangle(box(532, 750, 610, 810), fill=m, outline=k, width=ow)
        d.arc(box(360, 170, 640, 450), 200, 300, fill=l, width=int(18 * q))
    elif shape == "helmet":
        d.ellipse(box(270, 230, 730, 700), fill=m, outline=k, width=ow * 2)
        d.rectangle(box(270, 470, 730, 760), fill=m)
        d.line(P([(270, 470), (270, 760), (730, 760), (730, 470)]), fill=k, width=ow * 2)
        d.rectangle(box(320, 480, 680, 580), fill=k)
        d.rectangle(box(320, 480, 680, 505), fill=rgb(pal[1], 150))
        d.polygon(P([(465, 130), (535, 130), (550, 250), (450, 250)]), fill=l, outline=k, width=ow)
        d.polygon(P([(270, 760), (370, 760), (350, 650), (270, 650)]), fill=k)
        d.polygon(P([(730, 760), (630, 760), (650, 650), (730, 650)]), fill=k)
    elif shape == "bolt":
        d.polygon(P([(580, 140), (290, 550), (470, 550), (400, 870), (730, 420), (540, 420)]),
                  fill=m, outline=l, width=ow * 2)
        d.polygon(P([(580, 140), (470, 300), (540, 300)]), fill=rgb(pal[1], 160))
    elif shape == "heart":
        d.ellipse(box(250, 260, 530, 540), fill=m, outline=k, width=ow)
        d.ellipse(box(470, 260, 750, 540), fill=m, outline=k, width=ow)
        d.polygon(P([(258, 450), (742, 450), (500, 800)]), fill=m)
        d.line(P([(258, 450), (500, 800), (742, 450)]), fill=k, width=ow)
        d.ellipse(box(320, 320, 400, 380), fill=rgb(pal[1], 190))
    return layer


def sparkles(img, rarity, pal, seed, region=(60, 60, 940, 940)):
    rnd = random.Random(seed)
    d = ImageDraw.Draw(img)
    w = img.size[0] / 1000.0
    for _ in range(SPARK[rarity]):
        x = rnd.uniform(region[0], region[2]) * w
        y = rnd.uniform(region[1], region[3]) * w
        r = rnd.uniform(10, 34) * w
        sparkle(d, x, y, r, rgb(pal[1], rnd.randint(110, 230)))


def rays(size, color, count, alpha, center=(0.5, 0.5)):
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx, cy = size * center[0], size * center[1]
    for i in range(count):
        a = i * 2 * math.pi / count
        da = math.pi / count * 0.55
        p = [(cx, cy)]
        for aa in (a - da, a + da):
            p.append((cx + math.cos(aa) * size, cy + math.sin(aa) * size))
        d.polygon(p, fill=color[:3] + (alpha,))
    return layer.filter(ImageFilter.GaussianBlur(size * 0.01))


def tint_bg(pal, size, boost=30):
    base = tuple(int(c * 0.9) + boost for c in rgb(pal[3])[:3])
    return radial(size, base, (5, 7, 12), 1.1).convert("RGBA")


# ---------------- картинки ----------------
def item_image(item, out):
    size = 600 * S
    pal = PAL[item["pal"]]
    rar = item["rarity"]
    bg = tint_bg(pal, (size, size), 25)
    if rar in ("legend", "mythic"):
        bg.alpha_composite(rays(size, rgb(RCOL[rar]), 14, 55))
    shape = draw_shape(item["shape"], int(size * 0.78), pal)
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    off = int(size * 0.11)
    layer.alpha_composite(shape, (off, off))
    bg.alpha_composite(glow_of(layer, rgb(RCOL[rar]), size * 0.045, 2.2))
    bg.alpha_composite(glow_of(layer, rgb(pal[0]), size * 0.012, 1.4))
    sh = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse([size * 0.25, size * 0.86, size * 0.75, size * 0.92], fill=(0, 0, 0, 120))
    bg.alpha_composite(sh.filter(ImageFilter.GaussianBlur(size * 0.012)))
    bg.alpha_composite(layer)
    sparkles(bg, rar, pal, item["id"])
    d = ImageDraw.Draw(bg)
    d.rounded_rectangle([6, 6, size - 7, size - 7], radius=int(size * 0.05),
                        outline=rgb(RCOL[rar]), width=int(size * 0.012))
    d.rectangle([size * 0.2, size * 0.955, size * 0.8, size * 0.975], fill=rgb(RCOL[rar]))
    bg.convert("RGB").resize((600, 600), Image.LANCZOS).save(out, "JPEG", quality=90)


def crate_layer(size, pal):
    m, l, k = rgb(pal[0]), rgb(pal[1]), rgb(pal[2])
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    q = size / 1000.0
    dark = tuple(int(c * 0.28) for c in k[:3]) + (255,)
    mid = tuple(int(c * 0.55) for c in k[:3]) + (255,)

    def P(pts):
        return [(x * q, y * q) for x, y in pts]
    d.polygon(P([(790, 520), (900, 430), (900, 720), (790, 830)]), fill=dark)
    d.polygon(P([(190, 520), (790, 520), (790, 830), (190, 830)]), fill=mid)
    for x in (340, 490, 640):
        d.line(P([(x, 520), (x, 830)]), fill=dark, width=max(2, int(5 * q)))
    d.polygon(P([(190, 520), (300, 430), (900, 430), (790, 520)]), fill=l)
    d.polygon(P([(215, 520), (310, 445), (880, 445), (775, 520)]), fill=rgb(pal[0]))
    d.rectangle([q * 190, q * 520, q * 790, q * 585], fill=m)
    d.polygon(P([(790, 520), (900, 430), (900, 480), (790, 585)]), fill=k)
    d.rounded_rectangle([q * 450, q * 545, q * 530, q * 640], radius=int(14 * q), fill=l,
                        outline=k, width=max(2, int(6 * q)))
    d.ellipse([q * 478, q * 575, q * 502, q * 599], fill=k)
    d.polygon(P([(484, 595), (496, 595), (500, 625), (480, 625)]), fill=k)
    for x0 in (190, 760):
        d.rectangle([q * x0, q * 520, q * (x0 + 30), q * 830], fill=m)
    return layer


def case_image(case, out):
    size = 600 * S
    pal = PAL[case["pal"]]
    tier = {"free": 0, "cheap": 1, "event": 2, "mix": 2, "packs": 2, "pro": 3}[case["cat"]]
    bg = tint_bg(pal, (size, size), 30)
    bg.alpha_composite(rays(size, rgb(pal[0]), 12 + tier * 2, 38 + tier * 8, (0.5, 0.52)))
    crate = crate_layer(size, pal)
    g = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(g).ellipse([size * 0.25, size * 0.28, size * 0.78, size * 0.52], fill=rgb(pal[1]))
    bg.alpha_composite(g.filter(ImageFilter.GaussianBlur(size * 0.05)))
    top_item = game.ITEMS[case["items"][-1]]
    mini = draw_shape(top_item["shape"], int(size * 0.5), pal)
    ml = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ml.alpha_composite(mini, (int(size * 0.25), int(size * 0.02)))
    bg.alpha_composite(glow_of(ml, rgb(RCOL["mythic"] if tier >= 2 else pal[1]), size * 0.035, 2.0))
    bg.alpha_composite(ml)
    sh = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse([size * 0.12, size * 0.8, size * 0.9, size * 0.9], fill=(0, 0, 0, 150))
    bg.alpha_composite(sh.filter(ImageFilter.GaussianBlur(size * 0.02)))
    bg.alpha_composite(glow_of(crate, rgb(pal[0]), size * 0.03, 1.2))
    bg.alpha_composite(crate)
    sparkles(bg, ["common", "rare", "epic", "legend"][tier], pal, case["id"])
    d = ImageDraw.Draw(bg)
    d.rounded_rectangle([6, 6, size - 7, size - 7], radius=int(size * 0.05),
                        outline=rgb(pal[0], 200), width=int(size * 0.01))
    bg.convert("RGB").resize((600, 600), Image.LANCZOS).save(out, "JPEG", quality=90)


def bolt_logo(size, pal):
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(size * 0.24), fill=rgb("#0c1224"),
                        outline=rgb(pal[0]), width=max(2, size // 22))
    layer.alpha_composite(draw_shape("bolt", int(size * 0.8), pal), (int(size * 0.1), int(size * 0.1)))
    return layer


def banner(out, title, sub, shape, palkey):
    W, H = 1000 * S, 500 * S
    pal = PAL[palkey]
    bg = tint_bg(pal, (W, H), 20)
    bg.alpha_composite(rays(max(W, H), rgb(pal[0]), 16, 26, (0.78, 0.5)).crop((0, 0, W, H)))
    big = draw_shape(shape, int(H * 0.95), pal)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    layer.alpha_composite(big, (int(W * 0.58), int(H * 0.03)))
    bg.alpha_composite(glow_of(layer, rgb(pal[0]), H * 0.05, 1.8))
    bg.alpha_composite(layer)
    rnd = random.Random(title)
    dd = ImageDraw.Draw(bg)
    for _ in range(14):
        sparkle(dd, rnd.uniform(0.52, 0.97) * W, rnd.uniform(0.05, 0.95) * H,
                rnd.uniform(8, 26) * S, rgb(pal[1], rnd.randint(90, 200)))
    d = ImageDraw.Draw(bg)
    x = 70 * S
    bg.alpha_composite(bolt_logo(96 * S, pal), (x, 70 * S))
    d.text((x + 116 * S, 92 * S), "FLASH BATTLE", font=font(34 * S), fill=rgb(pal[1]))
    d.text((x, 230 * S), title, font=font(86 * S), fill=(255, 255, 255, 255))
    d.text((x + 4 * S, 345 * S), sub, font=font(32 * S), fill=rgb(pal[1], 230))
    d.rounded_rectangle([x, 410 * S, x + 220 * S, 418 * S], radius=4 * S, fill=rgb(pal[0]))
    bg.convert("RGB").resize((1000, 500), Image.LANCZOS).save(out, "JPEG", quality=90)


def category_image(cat, title, out):
    W, H = 1000, 500
    ids = [c for c in game.CASE_ORDER if game.CASES[c]["cat"] == cat]
    pal = PAL[game.CASES[ids[len(ids) // 2]]["pal"]]
    bg = tint_bg(pal, (W, H), 20)
    d = ImageDraw.Draw(bg)
    n = len(ids)
    tile = min(330, int(W / (n + 0.4)))
    if n * tile <= W:
        gap = (W - n * tile) / (n + 1)
        xs = [int(gap + i * (tile + gap)) for i in range(n)]
    else:
        step = (W - tile) / (n - 1)
        xs = [int(i * step) for i in range(n)]
    for x, cid in zip(xs, ids):
        im = Image.open(os.path.join(ASSETS, "cases", cid + ".jpg")).convert("RGBA").resize((tile, tile), Image.LANCZOS)
        bg.alpha_composite(im, (x, H - tile - 20))
    d.text((40, 22), title, font=font(54), fill=(255, 255, 255, 255))
    d.rounded_rectangle([40, 92, 220, 98], radius=3, fill=rgb(pal[0]))
    bg.convert("RGB").save(out, "JPEG", quality=90)


def main():
    os.makedirs(os.path.join(ASSETS, "cases"), exist_ok=True)
    os.makedirs(os.path.join(ASSETS, "items"), exist_ok=True)
    for cid in game.CASE_ORDER:
        case_image(game.CASES[cid], os.path.join(ASSETS, "cases", cid + ".jpg"))
    for iid, it in game.ITEMS.items():
        item_image(it, os.path.join(ASSETS, "items", iid.replace(".", "_") + ".jpg"))
    for cat, name in (("free", "БЕСПЛАТНЫЕ"), ("cheap", "ДЕШЁВЫЕ"), ("mix", "МИКС"), ("pro", "ПРЕМИУМ")):
        category_image(cat, name, os.path.join(ASSETS, f"cat_{cat}.jpg"))
    banners = [
        ("menu", "FLASH", "Открывай кейсы. Собирай редкое.", "bolt", "blue"),
        ("inv", "ИНВЕНТАРЬ", "Твоя коллекция предметов", "shield", "violet"),
        ("craft", "КРАФТ", "5 предметов = 1 редкее", "sword", "lava"),
        ("bonus", "БОНУС", "Заходи каждый день", "star", "sun"),
        ("top", "ТОП", "Самые богатые игроки", "crown", "gold"),
        ("friends", "ДРУЗЬЯ", "Приглашай и получай монеты", "heart", "magenta"),
        ("profile", "ПРОФИЛЬ", "Твоя статистика", "gem", "teal"),
    ]
    for name, title, sub, shape, pk in banners:
        banner(os.path.join(ASSETS, name + ".jpg"), title, sub, shape, pk)
    # лёгкие версии для mini app (быстрее грузятся через туннель)
    for sub in ("cases", "items"):
        d = os.path.join(ASSETS, sub)
        for fn in os.listdir(d):
            fp = os.path.join(d, fn)
            im = Image.open(fp)
            if im.width > 360:
                im.convert("RGB").resize((360, 360), Image.LANCZOS).save(fp, "JPEG", quality=84, optimize=True)
    print("готово:", len(os.listdir(os.path.join(ASSETS, "items"))), "предметов,",
          len(os.listdir(os.path.join(ASSETS, "cases"))), "кейсов")


if __name__ == "__main__":
    main()
