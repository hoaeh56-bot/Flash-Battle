"""Графика Flash Battle (новая): кейсы-сундуки, подарки по редкостям, NFT-постеры, стартовая плашка.
Запуск: python tools/make_art_pro.py  (нужны Pillow и numpy). Готовые картинки лежат в assets/."""
import math
import os
import random
import sys

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
FONTP = os.path.join(ROOT, "tools", "fonts", "Montserrat.ttf")
W = 1024


# ---------------------------------------------------------------- базовые функции
def hx(c, a=255):
    if isinstance(c, str):
        c = c.lstrip("#")
        c = tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    return (c[0], c[1], c[2], a)


def font(size, wght=800):
    f = ImageFont.truetype(FONTP, size)
    try:
        f.set_variation_by_axes([wght])
    except Exception:
        pass
    return f


def blank(w=W, h=W):
    return Image.new("RGBA", (w, h), (0, 0, 0, 0))


def vgrad(w, h, top, bot):
    t, b = np.array(top[:3], float), np.array(bot[:3], float)
    k = np.linspace(0, 1, max(h, 1))[:, None, None]
    arr = (t * (1 - k) + b * k) * np.ones((1, w, 1))
    a = np.full((max(h, 1), w, 1), 255.0)
    return Image.fromarray(np.concatenate([arr, a], 2).astype(np.uint8), "RGBA")


def radial(w, h, cx, cy, r, color, alpha=1.0, power=1.6, ry=None):
    ry = ry or r
    y, x = np.mgrid[0:h, 0:w]
    d = np.sqrt(((x - cx) / r) ** 2 + ((y - cy) / ry) ** 2)
    a = np.clip(1 - d, 0, 1) ** power * alpha * 255
    arr = np.zeros((h, w, 4), np.uint8)
    arr[..., 0], arr[..., 1], arr[..., 2], arr[..., 3] = color[0], color[1], color[2], a.astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def blur(im, r):
    return im.filter(ImageFilter.GaussianBlur(r))


def screen(base, top):
    """Световое наложение: яркие места добавляют свет, тёмные ничего не меняют."""
    t = Image.new("RGB", base.size, (0, 0, 0))
    t.paste(top.convert("RGB"), (0, 0), top.split()[3])
    out = ImageChops.screen(base.convert("RGB"), t).convert("RGBA")
    out.putalpha(base.split()[3])
    return out


def mk(w=W, h=W):
    return Image.new("L", (w, h), 0)


def rr(box, r, corners=None):
    m = mk()
    ImageDraw.Draw(m).rounded_rectangle(box, r, fill=255, corners=corners)
    return m


def poly(pts, smooth=0):
    m = mk()
    ImageDraw.Draw(m).polygon(pts, fill=255)
    if smooth:
        m = blur(m, smooth).point(lambda v: max(0, min(255, (v - 128) * 6 + 128)))
    return m


def ell(box):
    m = mk()
    ImageDraw.Draw(m).ellipse(box, fill=255)
    return m


def shift(m, dx, dy):
    return ImageChops.offset(m, dx, dy)


def tint(mask, color, alpha=1.0):
    l = Image.new("RGBA", mask.size, color[:3] + (255,))
    l.putalpha(mask.point(lambda v: int(v * alpha)))
    return l


def solid(mask, top, bot, gloss=0.22, rim=0.6, shade=0.4):
    """Объёмная заливка маски: градиент, световая кромка сверху, тень снизу, диагональный блик."""
    bb = mask.getbbox()
    if not bb:
        return blank(*mask.size)
    x0, y0, x1, y1 = bb
    layer = blank(*mask.size)
    layer.paste(vgrad(x1 - x0, y1 - y0, top, bot), (x0, y0))
    layer.putalpha(mask)
    up = ImageChops.subtract(mask, shift(mask, 0, 7))
    dn = ImageChops.subtract(mask, shift(mask, 0, -7))
    layer.alpha_composite(tint(blur(up, 1.6), (255, 255, 255), rim))
    layer.alpha_composite(tint(blur(dn, 2.0), (0, 0, 0), shade))
    if gloss:
        h, w = y1 - y0, x1 - x0
        yy, xx = np.mgrid[0:mask.size[1], 0:mask.size[0]]
        u = ((xx - x0) / max(w, 1) + (yy - y0) / max(h, 1)) / 2
        g = (np.clip(1 - u * 1.9, 0, 1) * gloss * 255).astype(np.uint8)
        gm = ImageChops.multiply(Image.fromarray(g, "L"), mask)
        layer.alpha_composite(tint(gm, (255, 255, 255), 1.0))
    return layer


def drop_shadow(mask, dx=0, dy=24, r=22, alpha=0.55):
    return tint(blur(shift(mask, dx, dy), r), (0, 0, 0), alpha)


def glow(mask, color, r=30, alpha=0.9):
    return tint(blur(mask, r), color, alpha)


def spark(layer, cx, cy, r, color=(255, 255, 255)):
    d = ImageDraw.Draw(layer)
    k = 0.15
    d.polygon([(cx, cy - r), (cx + r * k, cy - r * k), (cx + r, cy), (cx + r * k, cy + r * k),
               (cx, cy + r), (cx - r * k, cy + r * k), (cx - r, cy), (cx - r * k, cy - r * k)],
              fill=color + (255,))
    d.ellipse([cx - r * .16, cy - r * .16, cx + r * .16, cy + r * .16], fill=(255, 255, 255, 255))


def sparkles(img, n, seed, region=(80, 80, W - 80, W - 80), rmin=10, rmax=34, color=(255, 255, 255)):
    rnd = random.Random(seed)
    l = blank(*img.size)
    for _ in range(n):
        spark(l, rnd.randint(region[0], region[2]), rnd.randint(region[1], region[3]),
              rnd.randint(rmin, rmax), color)
    out = screen(img, blur(l, 1.2))
    return screen(out, blur(l, 7))


def dust(img, n, seed, colors, rmin=2, rmax=7, bokeh=6):
    rnd = random.Random(seed)
    l = blank(*img.size)
    d = ImageDraw.Draw(l)
    for _ in range(n):
        x, y, r = rnd.randint(0, img.size[0]), rnd.randint(0, img.size[1]), rnd.randint(rmin, rmax)
        c = rnd.choice(colors)
        d.ellipse([x - r, y - r, x + r, y + r], fill=c[:3] + (rnd.randint(70, 210),))
    bk = blank(*img.size)
    d2 = ImageDraw.Draw(bk)
    for _ in range(bokeh):
        x, y, r = rnd.randint(0, img.size[0]), rnd.randint(0, img.size[1]), rnd.randint(30, 80)
        c = rnd.choice(colors)
        d2.ellipse([x - r, y - r, x + r, y + r], fill=c[:3] + (46,))
    img = screen(img, blur(bk, 10))
    return screen(img, blur(l, 0.8))


def rays(size, origin, n, color, alpha, seed, spread=(-78, 78), length=1500, up=True):
    rnd = random.Random(seed)
    l = blank(*size)
    d = ImageDraw.Draw(l)
    ox, oy = origin
    for _ in range(n):
        a = math.radians(rnd.uniform(*spread) - (90 if up else -90))
        w = math.radians(rnd.uniform(1.5, 5.5))
        p1 = (ox + length * math.cos(a - w), oy + length * math.sin(a - w))
        p2 = (ox + length * math.cos(a + w), oy + length * math.sin(a + w))
        d.polygon([origin, p1, p2], fill=color[:3] + (int(alpha * rnd.uniform(.5, 1)),))
    fade = radial(size[0], size[1], ox, oy, length * 0.8, (255, 255, 255), 1.0, 0.7).split()[3]
    l.putalpha(ImageChops.multiply(l.split()[3], fade))
    return blur(l, 5)


def vignette(img, strength=0.55):
    w, h = img.size
    v = radial(w, h, w / 2, h / 2, max(w, h) * 0.78, (0, 0, 0), 1.0, 1.0).split()[3]
    inv = ImageChops.invert(v).point(lambda a: int(a * strength))
    img.alpha_composite(tint(inv, (0, 0, 0), 1.0))
    return img


def title_text(img, text, cy, size, top=(255, 255, 255), bot=(255, 214, 120), glow_col=(255, 200, 80), wght=900, spacing=0):
    f = font(size, wght)
    d = ImageDraw.Draw(img)
    tw = d.textlength(text, font=f) + spacing * (len(text) - 1)
    x = (img.size[0] - tw) / 2
    m = mk(*img.size)
    md = ImageDraw.Draw(m)
    cx = x
    for ch in text:
        md.text((cx, cy), ch, font=f, fill=255, anchor="lm")
        cx += md.textlength(ch, font=f) + spacing
    ol = m.filter(ImageFilter.MaxFilter(15))
    img.alpha_composite(tint(blur(ol, 14), glow_col, 0.55))
    img.alpha_composite(tint(shift(ol, 0, 8), (0, 0, 0), 0.85))
    img.alpha_composite(tint(ol, (14, 8, 30), 1.0))
    bb = m.getbbox()
    if bb:
        lay = blank(*img.size)
        lay.paste(vgrad(bb[2] - bb[0], bb[3] - bb[1], top, bot), (bb[0], bb[1]))
        lay.putalpha(m)
        img.alpha_composite(lay)
        hi = ImageChops.subtract(m, shift(m, 0, 4))
        img.alpha_composite(tint(hi, (255, 255, 255), 0.5))


def pill_text(img, text, cy, size, fg=(255, 255, 255), bg=(0, 0, 0), alpha=0.55, wght=800, spacing=4):
    f = font(size, wght)
    d = ImageDraw.Draw(img)
    tw = d.textlength(text, font=f) + spacing * (len(text) - 1)
    padx, pady = size * 0.9, size * 0.55
    x0, x1 = (img.size[0] - tw) / 2 - padx, (img.size[0] + tw) / 2 + padx
    y0, y1 = cy - size / 2 - pady, cy + size / 2 + pady
    m = mk(*img.size)
    ImageDraw.Draw(m).rounded_rectangle([x0, y0, x1, y1], (y1 - y0) / 2, fill=255)
    img.alpha_composite(tint(m, bg, alpha))
    edge = ImageChops.subtract(m, m.filter(ImageFilter.MinFilter(5)))
    img.alpha_composite(tint(edge, fg, 0.28))
    cx = (img.size[0] - tw) / 2
    for ch in text:
        d.text((cx, cy), ch, font=f, fill=fg + (255,), anchor="lm")
        cx += d.textlength(ch, font=f) + spacing


# ---------------------------------------------------------------- предметы-«дроп»
def gem_item(cx, cy, s, c1, c2):
    pts = [(cx - .5 * s, cy - .18 * s), (cx - .27 * s, cy - .46 * s), (cx + .27 * s, cy - .46 * s),
           (cx + .5 * s, cy - .18 * s), (cx, cy + .52 * s)]
    m = poly(pts, 3)
    out = glow(m, c1, s * .28, .85)
    out.alpha_composite(solid(m, c1, c2, gloss=.3))
    f = blank()
    d = ImageDraw.Draw(f)
    d.polygon([(cx - .27 * s, cy - .46 * s), (cx + .27 * s, cy - .46 * s), (cx + .16 * s, cy - .18 * s), (cx - .16 * s, cy - .18 * s)], fill=(255, 255, 255, 105))
    d.polygon([(cx - .5 * s, cy - .18 * s), (cx - .27 * s, cy - .46 * s), (cx - .16 * s, cy - .18 * s)], fill=(255, 255, 255, 50))
    d.polygon([(cx + .5 * s, cy - .18 * s), (cx + .27 * s, cy - .46 * s), (cx + .16 * s, cy - .18 * s)], fill=(0, 0, 0, 40))
    d.polygon([(cx - .16 * s, cy - .18 * s), (cx + .16 * s, cy - .18 * s), (cx, cy + .52 * s)], fill=(255, 255, 255, 38))
    d.line([(cx - .5 * s, cy - .18 * s), (cx + .5 * s, cy - .18 * s)], fill=(255, 255, 255, 120), width=3)
    f.putalpha(ImageChops.multiply(f.split()[3], m))
    out.alpha_composite(f)
    return out


def star_item(cx, cy, s, c1, c2):
    pts = []
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        r = s * (.5 if i % 2 == 0 else .22)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    m = poly(pts, 2.5)
    out = glow(m, c1, s * .3, .9)
    out.alpha_composite(solid(m, c1, c2, gloss=.35))
    return out


def coin_item(cx, cy, s, c1, c2):
    m = ell([cx - s * .5, cy - s * .5, cx + s * .5, cy + s * .5])
    inner = ell([cx - s * .38, cy - s * .38, cx + s * .38, cy + s * .38])
    out = glow(m, c1, s * .25, .8)
    out.alpha_composite(solid(m, c1, c2, gloss=.3))
    out.alpha_composite(solid(inner, c2, c1, gloss=.1, rim=.2, shade=.2))
    st = star_item(cx, cy, s * .46, (255, 255, 255), c1)
    st.putalpha(st.split()[3].point(lambda v: int(v * .75)))
    out.alpha_composite(st)
    return out


def heart_item(cx, cy, s, c1, c2):
    pts = []
    for i in range(120):
        t = i / 120 * 2 * math.pi
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((cx + x / 34 * s * 1.05, cy - y / 34 * s * 1.05 + s * .04))
    m = poly(pts, 1.5)
    out = glow(m, c1, s * .28, .9)
    out.alpha_composite(solid(m, c1, c2, gloss=.38))
    return out


def crown_item(cx, cy, s, c1, c2):
    pts = [(cx - .5 * s, cy + .32 * s), (cx - .5 * s, cy - .3 * s), (cx - .25 * s, cy), (cx, cy - .45 * s),
           (cx + .25 * s, cy), (cx + .5 * s, cy - .3 * s), (cx + .5 * s, cy + .32 * s)]
    m = poly(pts, 3)
    band = rr((cx - .52 * s, cy + .2 * s, cx + .52 * s, cy + .42 * s), s * .06)
    full = ImageChops.lighter(m, band)
    out = glow(full, c1, s * .28, .9)
    out.alpha_composite(solid(full, c1, c2, gloss=.35))
    d = ImageDraw.Draw(out)
    for gx, col in ((-.3, (255, 70, 110)), (0, (70, 200, 255)), (.3, (255, 70, 110))):
        d.ellipse([cx + gx * s - s * .06, cy + .31 * s - s * .06, cx + gx * s + s * .06, cy + .31 * s + s * .06], fill=col + (255,))
    return out


def bolt_item(cx, cy, s, c1, c2):
    pts = [(cx + .12 * s, cy - .52 * s), (cx - .32 * s, cy + .06 * s), (cx - .02 * s, cy + .06 * s),
           (cx - .14 * s, cy + .52 * s), (cx + .34 * s, cy - .1 * s), (cx + .04 * s, cy - .1 * s)]
    m = poly(pts, 2)
    out = glow(m, c1, s * .3, .95)
    out.alpha_composite(solid(m, c1, c2, gloss=.35))
    return out


ITEM_FN = {"gem": gem_item, "star": star_item, "coin": coin_item, "heart": heart_item, "crown": crown_item, "bolt": bolt_item}


def burst(img, specs, cy_hint=0):
    for kind, cx, cy, s, c1, c2 in specs:
        img.alpha_composite(ITEM_FN[kind](cx, cy, s, c1, c2))
    return img


# ---------------------------------------------------------------- сундук
THEMES = {
    "gta6": dict(bg=((38, 8, 84), (255, 96, 150)), glow=(255, 90, 200), body=((255, 70, 170), (140, 14, 100)),
                 metal=((255, 236, 150), (214, 150, 30)), lidc=((120, 26, 120), (62, 10, 80)),
                 title="GTA 6", sub="ВЕЛИКОЕ ОТКРЫТИЕ", tcol=((255, 255, 255), (255, 170, 230)), gl=(255, 60, 200), synth=True,
                 items=[("gem", 512, 330, 220, (110, 240, 255), (20, 130, 220)), ("heart", 346, 420, 130, (255, 100, 170), (190, 20, 100)),
                        ("star", 690, 410, 130, (255, 236, 140), (240, 160, 20)), ("coin", 252, 480, 90, (255, 220, 110), (210, 130, 20)),
                        ("coin", 786, 486, 90, (255, 220, 110), (210, 130, 20))]),
    "farm": dict(bg=((50, 10, 70), (190, 40, 130)), glow=(255, 80, 190), body=((255, 92, 190), (150, 20, 110)),
                 metal=((255, 240, 190), (230, 170, 80)), lidc=((130, 30, 120), (70, 14, 80)),
                 title="ФАРМ", sub="ЛЁГКИЙ СТАРТ", tcol=((255, 255, 255), (255, 190, 235)), gl=(255, 80, 200),
                 items=[("heart", 512, 330, 230, (255, 120, 190), (220, 30, 120)), ("gem", 352, 420, 125, (140, 220, 255), (50, 120, 230)),
                        ("star", 676, 410, 125, (255, 236, 150), (250, 170, 40)), ("coin", 258, 482, 88, (255, 225, 150), (220, 150, 40)),
                        ("heart", 780, 488, 82, (255, 150, 200), (220, 50, 130))]),
    "classic": dict(bg=((4, 40, 40), (16, 128, 84)), glow=(60, 255, 170), body=((62, 214, 130), (12, 100, 64)),
                    metal=((240, 255, 220), (150, 200, 120)), lidc=((18, 96, 70), (8, 54, 44)),
                    title="КЛАССИКА", sub="ВЫГОДНЫЙ ДРОП", tcol=((255, 255, 255), (170, 255, 210)), gl=(60, 255, 170),
                    items=[("gem", 512, 330, 220, (130, 255, 190), (20, 170, 110)), ("coin", 350, 424, 120, (255, 226, 140), (214, 150, 30)),
                           ("star", 676, 412, 126, (255, 240, 160), (240, 170, 30)), ("coin", 254, 484, 84, (255, 226, 140), (214, 150, 30)),
                           ("gem", 784, 488, 90, (120, 220, 255), (30, 120, 220))]),
    "premium": dict(bg=((22, 8, 64), (96, 40, 190)), glow=(168, 100, 255), body=((158, 96, 255), (68, 26, 150)),
                    metal=((255, 240, 170), (220, 160, 40)), lidc=((70, 30, 150), (34, 14, 90)),
                    title="ПРЕМИУМ", sub="СЕРЬЁЗНЫЕ ПОДАРКИ", tcol=((255, 255, 255), (210, 180, 255)), gl=(168, 100, 255),
                    items=[("crown", 512, 332, 230, (255, 226, 120), (240, 150, 20)), ("gem", 348, 424, 128, (200, 140, 255), (110, 50, 220)),
                           ("gem", 678, 414, 130, (120, 220, 255), (40, 120, 230)), ("star", 256, 484, 88, (255, 236, 150), (240, 160, 30)),
                           ("star", 782, 488, 88, (255, 236, 150), (240, 160, 30))]),
    "elite": dict(bg=((8, 8, 12), (58, 44, 14)), glow=(255, 190, 60), body=((58, 58, 70), (16, 16, 22)),
                  metal=((255, 232, 140), (200, 140, 20)), lidc=((40, 40, 52), (14, 14, 20)),
                  title="ЭЛИТА", sub="ТОЛЬКО ТОП", tcol=((255, 250, 220), (255, 190, 60)), gl=(255, 190, 60),
                  items=[("crown", 512, 330, 236, (255, 230, 130), (240, 150, 10)), ("gem", 348, 424, 128, (255, 90, 120), (190, 20, 60)),
                         ("gem", 678, 414, 130, (255, 215, 120), (220, 140, 20)), ("coin", 256, 486, 90, (255, 226, 130), (214, 140, 20)),
                         ("bolt", 784, 484, 96, (255, 240, 150), (250, 170, 30))]),
    "mini": dict(bg=((4, 30, 50), (20, 130, 170)), glow=(70, 220, 255), body=((70, 200, 240), (14, 100, 150)),
                 metal=((235, 250, 255), (150, 200, 220)), lidc=((20, 90, 130), (8, 50, 80)),
                 title="МИНИ", sub="МАЛЕНЬКАЯ ЦЕНА", tcol=((255, 255, 255), (170, 235, 255)), gl=(70, 220, 255),
                 items=[("star", 512, 332, 220, (255, 240, 160), (240, 170, 30)), ("coin", 350, 424, 120, (255, 226, 140), (214, 150, 30)),
                        ("gem", 676, 414, 126, (130, 230, 255), (30, 140, 230)), ("coin", 254, 484, 84, (255, 226, 140), (214, 150, 30)),
                        ("star", 784, 488, 88, (255, 240, 160), (240, 170, 30))]),
    "love": dict(bg=((60, 6, 40), (230, 60, 120)), glow=(255, 100, 170), body=((255, 110, 170), (160, 24, 90)),
                 metal=((255, 235, 220), (240, 170, 150)), lidc=((150, 30, 90), (80, 12, 56)),
                 title="ЛЮБОВЬ", sub="ДЛЯ СВОИХ", tcol=((255, 255, 255), (255, 190, 220)), gl=(255, 100, 170),
                 items=[("heart", 512, 330, 236, (255, 120, 170), (220, 20, 100)), ("heart", 346, 424, 128, (255, 160, 200), (210, 40, 120)),
                        ("heart", 678, 414, 130, (255, 90, 150), (190, 10, 80)), ("star", 256, 486, 88, (255, 236, 150), (240, 160, 30)),
                        ("gem", 784, 488, 92, (255, 150, 220), (190, 30, 150))]),
    "party": dict(bg=((60, 20, 4), (240, 130, 30)), glow=(255, 170, 60), body=((255, 160, 50), (170, 70, 8)),
                  metal=((255, 245, 190), (235, 180, 60)), lidc=((160, 70, 14), (90, 34, 6)),
                  title="ВЕЧЕРИНКА", sub="ПРАЗДНИЧНЫЙ ДРОП", tcol=((255, 255, 255), (255, 220, 150)), gl=(255, 170, 60),
                  items=[("star", 512, 330, 230, (255, 240, 150), (250, 170, 20)), ("bolt", 350, 424, 124, (255, 240, 130), (250, 150, 20)),
                         ("gem", 678, 414, 128, (255, 150, 200), (220, 40, 130)), ("coin", 256, 486, 88, (255, 226, 130), (214, 140, 20)),
                         ("heart", 784, 488, 90, (255, 130, 130), (220, 40, 60))]),
    "zoo": dict(bg=((10, 40, 6), (110, 190, 40)), glow=(170, 255, 80), body=((130, 220, 70), (50, 120, 20)),
                metal=((250, 255, 210), (190, 220, 120)), lidc=((60, 130, 30), (26, 76, 12)),
                title="ЗВЕРИНЕЦ", sub="ПУШИСТЫЕ ДРУЗЬЯ", tcol=((255, 255, 255), (210, 255, 160)), gl=(170, 255, 80),
                items=[("heart", 512, 332, 220, (255, 190, 120), (230, 110, 30)), ("star", 350, 424, 124, (255, 240, 150), (240, 170, 30)),
                       ("gem", 678, 414, 126, (150, 255, 180), (30, 170, 90)), ("coin", 256, 486, 88, (255, 226, 130), (214, 140, 20)),
                       ("coin", 784, 488, 88, (255, 226, 130), (214, 140, 20))]),
    "royal": dict(bg=((4, 14, 50), (30, 90, 200)), glow=(90, 160, 255), body=((70, 130, 255), (20, 50, 160)),
                  metal=((255, 244, 180), (225, 170, 50)), lidc=((24, 60, 150), (10, 28, 90)),
                  title="КОРОЛЕВСКИЙ", sub="ДЛЯ ИЗБРАННЫХ", tcol=((255, 255, 255), (190, 215, 255)), gl=(90, 160, 255),
                  items=[("crown", 512, 330, 240, (255, 230, 130), (240, 150, 20)), ("gem", 348, 424, 128, (130, 220, 255), (30, 120, 230)),
                         ("gem", 678, 414, 130, (190, 150, 255), (100, 50, 220)), ("star", 256, 486, 90, (255, 236, 150), (240, 160, 30)),
                         ("coin", 784, 488, 90, (255, 226, 130), (214, 140, 20))]),
    "legend": dict(bg=((40, 2, 6), (200, 20, 40)), glow=(255, 70, 70), body=((230, 40, 60), (110, 8, 24)),
                   metal=((255, 232, 140), (210, 140, 20)), lidc=((120, 14, 30), (60, 4, 14)),
                   title="ЛЕГЕНДА", sub="ТОЛЬКО ДЛЯ СМЕЛЫХ", tcol=((255, 250, 220), (255, 170, 90)), gl=(255, 70, 70),
                   items=[("crown", 512, 330, 240, (255, 230, 130), (240, 150, 10)), ("bolt", 348, 424, 128, (255, 240, 150), (250, 170, 30)),
                          ("gem", 678, 414, 130, (255, 110, 130), (200, 20, 60)), ("star", 256, 486, 90, (255, 236, 150), (240, 160, 30)),
                          ("coin", 784, 488, 90, (255, 226, 130), (214, 140, 20))]),
}


def bg_scene(t, seed):
    img = vgrad(W, W, t["bg"][0], t["bg"][1])
    g = t["glow"]
    img.alpha_composite(radial(W, W, 512, 520, 640, g, .75, 1.4))
    if t.get("synth"):
        sun = blank()
        sm = ell([172, 150, 852, 830])
        sun.alpha_composite(solid(sm, (255, 236, 120), (255, 70, 150), gloss=0, rim=0, shade=0))
        for i in range(7):
            y = 400 + i * 22
            ImageDraw.Draw(sun).rectangle([300, y, 724, y + 4 + i * 2], fill=(0, 0, 0, 0))
        sa = sun.split()[3]
        cut = mk()
        cd = ImageDraw.Draw(cut)
        for i in range(7):
            y = 410 + i * 20
            cd.rectangle([300, y, 724, y + 3 + i * 2], fill=255)
        sa = ImageChops.subtract(sa, cut)
        sun.putalpha(sa.point(lambda v: int(v * .9)))
        img.alpha_composite(sun)
        grid = blank()
        gd = ImageDraw.Draw(grid)
        for i in range(-12, 13):
            gd.line([(512 + i * 28, 700), (512 + i * 150, W)], fill=(255, 120, 230, 120), width=3)
        for k in range(1, 8):
            y = 700 + (k / 8) ** 1.7 * 324
            gd.line([(0, y), (W, y)], fill=(255, 120, 230, 120), width=3)
        gm = mk()
        ImageDraw.Draw(gm).rectangle([0, 700, W, W], fill=255)
        grid.putalpha(ImageChops.multiply(grid.split()[3], gm))
        img = screen(img, blur(grid, 1.5))
    img = screen(img, rays((W, W), (512, 540), 22, g, 70, seed))
    img = dust(img, 70, seed + 3, [(255, 255, 255), g, (255, 230, 150)])
    return img


def chest(key, with_bg=True):
    t = THEMES[key]
    img = bg_scene(t, hash(key) % 1000) if with_bg else blank()
    g = t["glow"]
    # тень на полу
    img.alpha_composite(tint(blur(ell([170, 820, 854, 930]), 26), (0, 0, 0), .7))
    img.alpha_composite(tint(blur(ell([220, 850, 804, 900]), 18), g, .25))
    # откинутая крышка (задняя стенка)
    lid = rr((246, 196, 778, 540), 84, corners=(True, True, False, False))
    img.alpha_composite(drop_shadow(lid, 0, 18, 18, .45))
    img.alpha_composite(solid(lid, t["body"][0], t["body"][1], gloss=.3, rim=.5, shade=.45))
    trim = ImageChops.subtract(lid.filter(ImageFilter.MinFilter(9)), lid.filter(ImageFilter.MinFilter(35)))
    img.alpha_composite(solid(trim, t["metal"][0], t["metal"][1], gloss=.3, rim=.5, shade=.3))
    inner = lid.filter(ImageFilter.MinFilter(81))
    img.alpha_composite(solid(inner, t["lidc"][0], t["lidc"][1], gloss=.08, rim=.2, shade=.3))
    bar = rr((470, 196, 554, 540), 6)
    img.alpha_composite(solid(bar, t["metal"][0], t["metal"][1], gloss=.25))
    # проём сундука: свет изнутри
    opening = poly([(236, 580), (788, 580), (756, 520), (268, 520)], 2)
    img.alpha_composite(solid(opening, (255, 255, 255), g, gloss=0, rim=0, shade=.0))
    img.alpha_composite(radial(W, W, 512, 548, 330, (255, 255, 255), 1.0, .8, ry=70))
    # столб света
    beam_m = poly([(300, 552), (724, 552), (940, -200), (84, -200)], 0)
    fade = np.linspace(1, 0, W)[:, None] ** 1.4
    beam_a = (np.array(beam_m, float) / 255 * (np.clip((np.arange(W)[:, None] - -100) / (552 + 100), 0, 1)) * 120)
    beam = Image.fromarray(np.dstack([np.full((W, W), g[0]), np.full((W, W), g[1]), np.full((W, W), g[2]), beam_a.astype(np.uint8)]).astype(np.uint8), "RGBA")
    img = screen(img, blur(beam, 18))
    img = screen(img, radial(W, W, 512, 470, 520, (255, 255, 255), .5, 2.0))
    # выпрыгивающий дроп
    burst(img, t["items"])
    # корпус
    body = rr((226, 566, 798, 868), 42)
    img.alpha_composite(drop_shadow(body, 0, 20, 20, .5))
    img.alpha_composite(solid(body, t["body"][0], t["body"][1], gloss=.3, rim=.5, shade=.45))
    grain = blank()
    gd = ImageDraw.Draw(grain)
    for y in (628, 690, 752, 812):
        gd.line([(226, y), (798, y)], fill=(0, 0, 0, 60), width=3)
        gd.line([(226, y + 3), (798, y + 3)], fill=(255, 255, 255, 22), width=2)
    grain.putalpha(ImageChops.multiply(grain.split()[3], body))
    img.alpha_composite(grain)
    # металл: верхний обод, ремни, основание
    rim_top = rr((212, 560, 812, 616), 24)
    img.alpha_composite(solid(rim_top, t["metal"][0], t["metal"][1], gloss=.35))
    base = rr((212, 822, 812, 876), 20)
    img.alpha_composite(solid(base, t["metal"][1], (60, 40, 10), gloss=.1))
    for bx in (300, 654):
        band = rr((bx, 566, bx + 70, 872), 12)
        img.alpha_composite(solid(band, t["metal"][0], t["metal"][1], gloss=.35))
        for ry_ in (650, 730, 800):
            r_ = ell([bx + 35 - 10, ry_ - 10, bx + 35 + 10, ry_ + 10])
            img.alpha_composite(solid(r_, (255, 255, 255), t["metal"][1], gloss=.3, rim=.4, shade=.4))
    # замок
    lock = rr((452, 596, 572, 724), 26)
    img.alpha_composite(drop_shadow(lock, 0, 10, 10, .5))
    img.alpha_composite(solid(lock, t["metal"][0], t["metal"][1], gloss=.4))
    kh = blank()
    kd = ImageDraw.Draw(kh)
    kd.ellipse([498, 636, 526, 664], fill=(30, 18, 10, 255))
    kd.polygon([(505, 658), (519, 658), (524, 696), (500, 696)], fill=(30, 18, 10, 255))
    img.alpha_composite(kh)
    # блик на корпусе
    hl = poly([(240, 640), (420, 640), (330, 860), (240, 860)], 6)
    img.alpha_composite(tint(hl, (255, 255, 255), .08))
    img = sparkles(img, 14, hash(key) % 77 + 1, region=(120, 90, 904, 560))
    if with_bg:
        img = vignette(img, .5)
        title_text(img, t["title"], 118 if not t.get("synth") else 104, 120 if len(t["title"]) < 8 else 96, t["tcol"][0], t["tcol"][1], t["gl"], spacing=3)
        pill_text(img, t["sub"], 952, 32, spacing=5)
    return img


# ---------------------------------------------------------------- подарок-коробка
GIFT_PAL = {
    "common": dict(body=((156, 172, 198), (82, 96, 124)), rib=((240, 244, 252), (168, 178, 200)), glow=(150, 170, 210), bg=((26, 30, 44), (9, 11, 20)), sp=6),
    "rare": dict(body=((84, 150, 255), (28, 66, 188)), rib=((255, 255, 255), (196, 214, 255)), glow=(60, 130, 255), bg=((8, 20, 60), (6, 10, 28)), sp=10),
    "epic": dict(body=((186, 100, 255), (92, 34, 186)), rib=((255, 230, 130), (224, 150, 30)), glow=(170, 80, 255), bg=((26, 8, 60), (10, 6, 28)), sp=14),
    "legend": dict(body=((255, 190, 56), (222, 104, 8)), rib=((255, 104, 104), (186, 28, 40)), glow=(255, 170, 40), bg=((56, 26, 4), (22, 10, 4)), sp=20),
    "mythic": dict(body=((255, 80, 100), (140, 14, 44)), rib=((74, 66, 88), (22, 18, 30)), glow=(255, 60, 90), bg=((60, 6, 22), (20, 4, 12)), sp=28),
}


def loop_mask(cx, cy, ang, lw=250, lh=150, hole=.58):
    big = mk(600, 600)
    d = ImageDraw.Draw(big)
    d.ellipse([300 - lw / 2, 300 - lh / 2, 300 + lw / 2, 300 + lh / 2], fill=255)
    big2 = big.copy()
    d2 = ImageDraw.Draw(big2)
    d2.ellipse([300 - lw / 2 * hole - 4, 300 - lh / 2 * hole - 4, 300 + lw / 2 * hole + 4, 300 + lh / 2 * hole + 4], fill=0)
    out = []
    for m in (big, big2):
        m = m.rotate(ang, resample=Image.BICUBIC)
        full = mk()
        full.paste(m, (int(cx - 300), int(cy - 300)))
        out.append(full)
    return out


def gift_box(pal_key, with_bg=True, cx=512, cy=540, scale=1.0):
    p = GIFT_PAL[pal_key]
    g = p["glow"]
    img = vgrad(W, W, p["bg"][0], p["bg"][1]) if with_bg else blank()
    if with_bg:
        img.alpha_composite(radial(W, W, 512, 560, 620, g, .8, 1.4))
        img = screen(img, rays((W, W), (512, 560), 20, g, 60, hash(pal_key) % 500))
        img = dust(img, 40 + p["sp"] * 3, hash(pal_key) % 99, [(255, 255, 255), g], bokeh=5)
    L = blank()
    # тень
    L.alpha_composite(tint(blur(ell([220, 830, 804, 930]), 28), (0, 0, 0), .75))
    body = rr((296, 520, 728, 868), 38)
    lid = rr((262, 424, 762, 546), 34)
    L.alpha_composite(drop_shadow(body, 0, 18, 20, .5))
    L.alpha_composite(solid(body, p["body"][0], p["body"][1], gloss=.32, rim=.55, shade=.5))
    L.alpha_composite(solid(lid, p["body"][0], tuple(int(c * .82) for c in p["body"][1]), gloss=.35, rim=.6, shade=.4))
    # ленты
    v = rr((470, 424, 554, 868), 6)
    rib = solid(v, p["rib"][0], p["rib"][1], gloss=.3, rim=.5, shade=.35)
    union = ImageChops.lighter(body, lid)
    rib.putalpha(ImageChops.multiply(rib.split()[3], union))
    L.alpha_composite(rib)
    # бант
    left_o, left_i = loop_mask(404, 392, 24)
    right_o, right_i = loop_mask(620, 392, -24)
    dark = (tuple(int(c * .55) for c in p["rib"][0]), tuple(int(c * .5) for c in p["rib"][1]))
    for mo, mi in ((left_o, left_i), (right_o, right_i)):
        L.alpha_composite(drop_shadow(mo, 0, 10, 8, .4))
        L.alpha_composite(solid(mo, p["rib"][0], p["rib"][1], gloss=.4, rim=.65, shade=.4))
        L.alpha_composite(solid(mi, dark[0], dark[1], gloss=0, rim=0, shade=.5))
    knot = rr((462, 352, 562, 448), 30)
    L.alpha_composite(drop_shadow(knot, 0, 8, 8, .45))
    L.alpha_composite(solid(knot, p["rib"][0], p["rib"][1], gloss=.45, rim=.7, shade=.5))
    # блик
    hl = poly([(310, 530), (440, 530), (360, 860), (310, 860)], 6)
    L.alpha_composite(tint(hl, (255, 255, 255), .1))
    if scale != 1.0 or (cx, cy) != (512, 540):
        s = int(W * scale)
        L = L.resize((s, s), Image.LANCZOS)
        out = blank()
        out.alpha_composite(L, (int(cx - s / 2), int(cy - s * 0.52)))
        L = out
    img.alpha_composite(glow(L.split()[3], g, 36, .55))
    img.alpha_composite(L)
    if with_bg:
        img = sparkles(img, p["sp"], hash(pal_key) % 55 + 2, region=(110, 90, 914, 700), rmin=10, rmax=32, color=(255, 255, 255))
        img = vignette(img, .5)
    return img


# ---------------------------------------------------------------- NFT
def nft_frame(key, size):
    f = os.path.join(ROOT, "tools", "frames", key + ".png")
    return Image.open(f).convert("RGBA").resize((size, size), Image.LANCZOS)


def nft_poster(key, name, rar):
    p = GIFT_PAL[rar]
    g = p["glow"]
    img = vgrad(W, W, p["bg"][0], p["bg"][1])
    img.alpha_composite(radial(W, W, 512, 470, 640, g, .9, 1.3))
    img = screen(img, rays((W, W), (512, 480), 20, g, 70, hash(key) % 300))
    img = dust(img, 60, hash(key) % 50, [(255, 255, 255), g])
    fr = nft_frame(key, 700)
    L = blank()
    L.alpha_composite(fr, (162, 120))
    img.alpha_composite(tint(blur(ell([220, 800, 804, 900]), 24), (0, 0, 0), .6))
    img.alpha_composite(glow(L.split()[3], g, 40, .8))
    img.alpha_composite(L)
    img = sparkles(img, 12, hash(key) % 31 + 3, region=(110, 90, 914, 760))
    img = vignette(img, .5)
    pill_text(img, name.upper(), 930, 46, spacing=3)
    return img


def nft_cover():
    t = THEMES["premium"]
    g = (150, 90, 255)
    img = vgrad(W, W, (14, 6, 44), (70, 30, 150))
    img.alpha_composite(radial(W, W, 512, 520, 660, g, .9, 1.3))
    img = screen(img, rays((W, W), (512, 560), 24, g, 70, 7))
    img = dust(img, 70, 5, [(255, 255, 255), g, (255, 220, 140)])
    ring = blank()
    ImageDraw.Draw(ring).ellipse([212, 252, 812, 852], outline=(255, 255, 255, 80), width=4)
    img = screen(img, blur(ring, 2))
    img.alpha_composite(tint(blur(ell([200, 820, 824, 920]), 26), (0, 0, 0), .6))
    for key, x, y, sz in (("wreath", 100, 370, 380), ("pendant", 552, 370, 380), ("durovcap", 190, 150, 330), ("pepe", 400, 120, 430)):
        L = blank()
        L.alpha_composite(nft_frame(key, sz), (x, y))
        img.alpha_composite(glow(L.split()[3], g, 30, .7))
        img.alpha_composite(L)
    img = sparkles(img, 16, 9, region=(110, 90, 914, 800))
    img = vignette(img, .5)
    title_text(img, "NFT", 906, 118, (255, 255, 255), (214, 190, 255), (170, 110, 255), spacing=14)
    return img


# ---------------------------------------------------------------- стартовая плашка 1000x500
def start_plate():
    w, h = 1024, 512
    img = vgrad(w, h, (16, 8, 44), (6, 8, 24))
    img.alpha_composite(radial(w, h, 250, 300, 460, (255, 70, 200), .55, 1.4))
    img.alpha_composite(radial(w, h, 800, 280, 460, (60, 150, 255), .6, 1.4))
    img.alpha_composite(radial(w, h, 512, 250, 520, (130, 80, 255), .5, 1.3))
    img = screen(img, rays((w, h), (512, 300), 26, (150, 120, 255), 64, 21, spread=(-86, 86), length=1300))
    img = dust(img, 90, 4, [(255, 255, 255), (140, 190, 255), (255, 150, 230)])
    # спрайты: сундук слева, подарки справа
    def sprite(art, size, x, y, g, ang=0):
        a = art.resize((size, size), Image.LANCZOS)
        if ang:
            a = a.rotate(ang, resample=Image.BICUBIC, expand=False)
        L = blank(w, h)
        L.alpha_composite(a, (x, y))
        img.alpha_composite(glow(L.split()[3], g, 26, .6))
        img.alpha_composite(L)
    sprite(chest("premium", with_bg=False), 400, -34, 96, (168, 100, 255), 5)
    sprite(gift_box("legend", with_bg=False), 360, 690, 104, (255, 170, 40), -6)
    # плавающий дроп между ними
    for kind, x, y, sz, c1, c2 in (("gem", 372, 372, 92, (110, 230, 255), (30, 120, 230)), ("star", 650, 376, 86, (255, 236, 140), (250, 160, 30)),
                                   ("heart", 150, 62, 58, (255, 110, 180), (200, 30, 110)), ("coin", 874, 66, 58, (255, 225, 130), (214, 140, 20)),
                                   ("gem", 560, 392, 60, (200, 140, 255), (110, 50, 220))):
        img.alpha_composite(ITEM_FN[kind](x, y, sz, c1, c2).crop((0, 0, w, h)) if False else ITEM_FN[kind](x, y, sz, c1, c2).crop((0, 0, w, h)))
    # логотип на тёмной подложке, чтобы читался
    scrim = radial(w, h, 512, 186, 360, (6, 4, 24), .78, 0.9, ry=150)
    img.alpha_composite(scrim)
    logo = Image.open(os.path.join(ASSETS, "logo_wm.png")).convert("RGBA")
    lw = 560
    logo = logo.resize((lw, int(logo.height * lw / logo.width)), Image.LANCZOS)
    L = blank(w, h)
    L.alpha_composite(logo, ((w - lw) // 2, 58))
    img.alpha_composite(glow(L.split()[3], (130, 150, 255), 26, .7))
    img.alpha_composite(L)
    pill_text(img, "ОТКРЫВАЙ КЕЙСЫ  ·  СОБИРАЙ РЕДКОЕ", 452, 24, fg=(255, 255, 255), bg=(20, 12, 60), alpha=.75, spacing=3)
    img = sparkles(img, 16, 13, region=(60, 40, 964, 470), rmin=8, rmax=26)
    img = vignette(img, .55)
    return img.convert("RGB").resize((1000, 500), Image.LANCZOS)


# ---------------------------------------------------------------- иконки интерфейса
def icon_from(layer, name, size=160):
    a = layer.split()[3]
    obj = a.point(lambda v: 255 if v >= 250 else 0).filter(ImageFilter.MaxFilter(5))
    layer = layer.copy()
    layer.putalpha(ImageChops.multiply(a, blur(obj, 1.2)))   # убираем ореол свечения, оставляем объект
    bb = layer.split()[3].point(lambda v: 255 if v > 24 else 0).getbbox()
    crop = layer.crop(bb)
    k = (size - 14) / max(crop.size)
    crop = crop.resize((max(1, int(crop.width * k)), max(1, int(crop.height * k))), Image.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.alpha_composite(crop, ((size - crop.width) // 2, (size - crop.height) // 2))
    out.save(os.path.join(ASSETS, "icons", name + ".png"))


def make_icons():
    def single(kind, c1, c2, s=620):
        l = blank()
        l.alpha_composite(ITEM_FN[kind](512, 512, s, c1, c2))
        # у иконок свечение не нужно: оставляем только объём
        return l
    icon_from(single("star", (255, 232, 120), (246, 150, 20)), "star")
    icon_from(single("gem", (255, 120, 190), (190, 24, 110)), "gem")
    icon_from(single("bolt", (255, 240, 130), (250, 150, 20)), "bolt")
    icon_from(gift_box("rare", with_bg=False), "gift")
    print("иконки")


# ---------------------------------------------------------------- запуск
def save(img, path, size, q=92):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.convert("RGB").resize((size, size), Image.LANCZOS).save(path, "JPEG", quality=q, optimize=True)


def main(only=None):
    todo = only or ["cases", "gifts", "nft", "plate", "icons"]
    if "cases" in todo:
        for key in THEMES:
            save(chest(key), os.path.join(ASSETS, "cases", key + ".jpg"), 512)
            print("кейс", key)
    if "gifts" in todo:
        for r in GIFT_PAL:
            save(gift_box(r), os.path.join(ASSETS, "gifts", r + ".jpg"), 360)
            print("подарок", r)
    if "nft" in todo:
        for key, name, r in (("wreath", "Wreath", "rare"), ("pendant", "Pendant", "epic"),
                             ("durovcap", "Durov's Cap", "legend"), ("pepe", "Pepe", "mythic")):
            save(nft_poster(key, name, r), os.path.join(ASSETS, "nft", key + ".jpg"), 360)
        save(nft_cover(), os.path.join(ASSETS, "cases", "nft.jpg"), 512)
        print("nft")
    if "icons" in todo:
        make_icons()
    if "plate" in todo:
        start_plate().save(os.path.join(ASSETS, "menu.jpg"), "JPEG", quality=92, optimize=True)
        print("плашка")


if __name__ == "__main__":
    main(sys.argv[1:] or None)
