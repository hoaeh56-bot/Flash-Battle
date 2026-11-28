"""Картинки подарков Flashgram: assets/gifts/<редкость>.jpg и assets/cases/flashgram.jpg. Запуск: python tools/make_gift_art.py"""
import math
import os
import random
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import make_icons as mi  # noqa: E402

RCOL = {"common": "#9aa4b2", "rare": "#3b82f6", "epic": "#a855f7", "legend": "#f59e0b", "mythic": "#ef4444"}
SPARK = {"common": 4, "rare": 8, "epic": 12, "legend": 18, "mythic": 26}
SZ = 360


def hx(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def background(color, seed):
    c = hx(color)
    bg = Image.new("RGB", (SZ, SZ), (10, 13, 22))
    px = bg.load()
    for y in range(SZ):
        for x in range(SZ):
            d = math.hypot(x - SZ / 2, y - SZ * 0.55) / (SZ * 0.62)
            k = max(0.0, 1 - d) ** 1.6
            px[x, y] = tuple(int(10 + (c[i] * 0.75 - 10) * k) for i in range(3))
    rnd = random.Random(seed)
    dr = ImageDraw.Draw(bg, "RGBA")
    for _ in range(SPARK.get(seed, 6)):
        x, y, r = rnd.randint(10, SZ - 10), rnd.randint(10, SZ - 10), rnd.randint(2, 5)
        dr.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, rnd.randint(90, 200)))
    return bg


def gift_img(size):
    tmp = tempfile.mkdtemp()
    mi.OUT, mi.OUTSZ = tmp, size
    mi.icon_gift()
    return Image.open(os.path.join(tmp, "gift.png")).convert("RGBA")


def main():
    os.makedirs(os.path.join(ROOT, "assets", "gifts"), exist_ok=True)
    g = gift_img(250)
    for r, col in RCOL.items():
        bg = background(col, r).convert("RGBA")
        glow = Image.new("RGBA", (SZ, SZ), (0, 0, 0, 0))
        glow.paste(Image.new("RGBA", (SZ, SZ), hx(col) + (150,)), (0, 0), g.split()[3].resize((SZ, SZ)).filter(ImageFilter.GaussianBlur(26)))
        bg = Image.alpha_composite(bg, glow)
        bg.alpha_composite(g, ((SZ - 250) // 2, 52))
        bg.convert("RGB").save(os.path.join(ROOT, "assets", "gifts", r + ".jpg"), quality=90)
    # кейс: большой подарок и звёзды
    bg = background("#f59e0b", "legend").convert("RGBA")
    big = gift_img(270)
    bg.alpha_composite(big, (45, 60))
    star = Image.open(os.path.join(ROOT, "assets", "icons", "star.png")).convert("RGBA")
    for x, y, s in ((10, 20, 80), (270, 40, 70), (250, 250, 90), (20, 250, 60)):
        bg.alpha_composite(star.resize((s, s), Image.LANCZOS), (x, y))
    bg.convert("RGB").save(os.path.join(ROOT, "assets", "cases", "flashgram.jpg"), quality=90)
    print("ok")


if __name__ == "__main__":
    main()
