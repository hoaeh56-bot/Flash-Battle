"""Рисует PNG-иконки интерфейса (вместо эмодзи) в assets/icons/. Запуск: python tools/make_icons.py"""
import math
import os

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "icons")
FONT = os.path.join(ROOT, "tools", "DejaVuSans-Bold.ttf")
N = 512
OUTSZ = 160


def hx(h, a=255):
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def grad(top, bot):
    g = Image.new("RGBA", (N, N))
    d = ImageDraw.Draw(g)
    t, b = hx(top), hx(bot)
    for y in range(N):
        k = y / (N - 1)
        d.line([(0, y), (N, y)], fill=tuple(int(t[i] + (b[i] - t[i]) * k) for i in range(4)))
    return g


class Ic:
    def __init__(self):
        self.im = Image.new("RGBA", (N, N), (0, 0, 0, 0))

    def fill(self, draw_fn, top, bot, edge=None, edge_w=10):
        """draw_fn(ImageDraw) рисует белую маску фигуры; заливаем градиентом + тёмный кант."""
        m = Image.new("L", (N, N), 0)
        draw_fn(ImageDraw.Draw(m))
        if edge:
            em = m.filter(ImageFilter.MaxFilter(edge_w * 2 + 1))
            self.im.paste(Image.new("RGBA", (N, N), hx(edge)), (0, 0), em)
        self.im.paste(grad(top, bot), (0, 0), m)
        return m

    def shine(self, mask, strength=70):
        """Мягкий блик в верхней части фигуры."""
        hl = Image.new("L", (N, N), 0)
        d = ImageDraw.Draw(hl)
        d.ellipse([N * .1, -N * .35, N * .9, N * .42], fill=strength)
        hl = ImageChops.multiply(hl.filter(ImageFilter.GaussianBlur(14)), mask)
        self.im.paste(Image.new("RGBA", (N, N), (255, 255, 255, 255)), (0, 0), hl)

    def shadow(self):
        a = self.im.split()[3].filter(ImageFilter.GaussianBlur(14))
        sh = Image.new("RGBA", (N, N), (0, 0, 0, 0))
        sh.paste(Image.new("RGBA", (N, N), (0, 0, 0, 110)), (0, 14), a)
        out = Image.alpha_composite(sh, self.im)
        return out

    def save(self, name):
        os.makedirs(OUT, exist_ok=True)
        self.shadow().resize((OUTSZ, OUTSZ), Image.LANCZOS).save(os.path.join(OUT, name + ".png"))


def star_pts(cx, cy, R, r, n=5, rot=-90):
    pts = []
    for i in range(n * 2):
        a = math.radians(rot + i * 180 / n)
        rr = R if i % 2 == 0 else r
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


def rr(d, box, r, fill=255):
    d.rounded_rectangle(box, r, fill=fill)


def icon_star():
    i = Ic()
    m = i.fill(lambda d: d.polygon(star_pts(256, 270, 215, 100), fill=255), "#ffe066", "#f59e0b", "#a8650a")
    i.shine(m)
    i.save("star")


def icon_gift():
    i = Ic()
    i.fill(lambda d: rr(d, (70, 220, 442, 450), 26), "#ff6b9a", "#d6245f", "#7d0d33")
    m = i.fill(lambda d: rr(d, (52, 150, 460, 240), 24), "#ff8fb4", "#e63a73", "#7d0d33")
    i.shine(m, 90)
    i.fill(lambda d: d.rectangle((226, 150, 286, 450), fill=255), "#ffe58a", "#f5a70a", "#a8650a", 6)
    for box in ((130, 62, 262, 160), (250, 62, 382, 160)):
        i.fill(lambda d, b=box: d.ellipse(b, fill=255), "#ffe58a", "#f5a70a", "#a8650a", 8)
    i.fill(lambda d: d.ellipse((222, 120, 290, 188), fill=255), "#fff0a6", "#f5a70a", "#a8650a", 6)
    i.save("gift")


def icon_ticket():
    i = Ic()

    def f(d):
        rr(d, (40, 130, 472, 382), 30)
        d.ellipse((10, 220, 80, 290), fill=0)
        d.ellipse((432, 220, 502, 290), fill=0)
    m = i.fill(f, "#8be9ff", "#1d9bd6", "#0b4f78")
    i.shine(m)
    d = ImageDraw.Draw(i.im)
    for y in range(150, 370, 36):
        d.rounded_rectangle((340, y, 352, y + 20), 5, fill=hx("#0b4f78", 200))
    d.polygon(star_pts(190, 258, 70, 32), fill=hx("#ffffff"))
    i.save("ticket")


def icon_trophy():
    i = Ic()
    for box in ((40, 110, 170, 250), (342, 110, 472, 250)):
        i.fill(lambda d, b=box: (d.ellipse(b, fill=255), d.ellipse((b[0] + 28, b[1] + 28, b[2] - 28, b[3] - 28), fill=0)),
               "#ffe066", "#d98a06", "#8a5207", 8)
    m = i.fill(lambda d: d.polygon([(110, 70), (402, 70), (380, 230), (330, 320), (182, 320), (132, 230)], fill=255),
               "#ffe066", "#f59e0b", "#8a5207")
    i.shine(m, 100)
    i.fill(lambda d: d.rectangle((226, 316, 286, 392), fill=255), "#f5b02a", "#b36a07", "#8a5207", 6)
    i.fill(lambda d: rr(d, (140, 390, 372, 452), 18), "#f5b02a", "#b36a07", "#8a5207", 8)
    d = ImageDraw.Draw(i.im)
    d.polygon(star_pts(256, 178, 56, 26), fill=hx("#fff7cc"))
    i.save("trophy")


def icon_medal(name, top, bot, edge, num):
    i = Ic()
    i.fill(lambda d: d.polygon([(150, 30), (260, 30), (300, 250), (200, 250)], fill=255), "#4f9bff", "#1d4ed8", "#0b2a78", 6)
    i.fill(lambda d: d.polygon([(362, 30), (252, 30), (212, 250), (312, 250)], fill=255), "#ff6b6b", "#c81e1e", "#6b0b0b", 6)
    m = i.fill(lambda d: d.ellipse((90, 190, 422, 490), fill=255), top, bot, edge, 10)
    i.shine(m, 90)
    d = ImageDraw.Draw(i.im)
    d.ellipse((130, 230, 382, 450), outline=hx(edge, 180), width=10)
    f = ImageFont.truetype(FONT, 170)
    d.text((256, 340), num, font=f, fill=hx(edge), anchor="mm")
    i.save(name)


def icon_user():
    i = Ic()
    i.fill(lambda d: d.ellipse((60, 290, 452, 700), fill=255), "#7db4ff", "#2f6df0", "#123a8f")
    m = i.fill(lambda d: d.ellipse((150, 50, 362, 262), fill=255), "#a5ccff", "#4f86f7", "#123a8f")
    i.shine(m)
    i.save("user")


def icon_users():
    i = Ic()
    i.fill(lambda d: d.ellipse((250, 290, 500, 620), fill=255), "#c9a2ff", "#7c3aed", "#3b1480")
    i.fill(lambda d: d.ellipse((300, 90, 454, 244), fill=255), "#d9bcff", "#8b4cf0", "#3b1480")
    i.fill(lambda d: d.ellipse((20, 300, 330, 650), fill=255), "#7db4ff", "#2f6df0", "#123a8f")
    m = i.fill(lambda d: d.ellipse((75, 70, 265, 260), fill=255), "#a5ccff", "#4f86f7", "#123a8f")
    i.shine(m)
    i.save("users")


def icon_gear():
    i = Ic()

    def f(d):
        cx = cy = 256
        pts = []
        for k in range(16):
            a0 = math.radians(k * 22.5 - 6)
            a1 = math.radians(k * 22.5 + 6)
            r = 225 if k % 2 == 0 else 175
            pts += [(cx + r * math.cos(a0), cy + r * math.sin(a0)), (cx + r * math.cos(a1), cy + r * math.sin(a1))]
        d.polygon(pts, fill=255)
        d.ellipse((165, 165, 347, 347), fill=0)
    m = i.fill(f, "#cbd5e1", "#64748b", "#1e293b", 8)
    i.shine(m, 80)
    i.fill(lambda d: d.ellipse((200, 200, 312, 312), fill=255), "#7dd3fc", "#0284c7", "#075985", 6)
    i.save("tools")


def icon_trash():
    i = Ic()
    m = i.fill(lambda d: d.polygon([(110, 170), (402, 170), (376, 460), (136, 460)], fill=255), "#ff8e8e", "#d63a3a", "#7a1414")
    i.shine(m)
    i.fill(lambda d: rr(d, (80, 110, 432, 166), 20), "#ffb1b1", "#e04f4f", "#7a1414", 8)
    i.fill(lambda d: rr(d, (190, 62, 322, 118), 18), "#ffb1b1", "#e04f4f", "#7a1414", 8)
    d = ImageDraw.Draw(i.im)
    for x in (196, 256, 316):
        d.rounded_rectangle((x - 9, 210, x + 9, 420), 9, fill=hx("#7a1414", 190))
    i.save("trash")


def icon_upload():
    i = Ic()
    i.fill(lambda d: (d.polygon([(256, 40), (420, 220), (320, 220), (320, 340), (192, 340), (192, 220), (92, 220)], fill=255)),
           "#a0f0c4", "#18a65e", "#0a5c33")
    m = i.fill(lambda d: rr(d, (70, 380, 442, 460), 24), "#a0f0c4", "#18a65e", "#0a5c33")
    i.shine(m)
    i.save("upload")


def icon_hammer():
    i = Ic()
    h = Image.new("L", (N, N), 0)
    ImageDraw.Draw(h).rounded_rectangle((226, 170, 286, 470), 22, fill=255)
    hh = h.rotate(-38, resample=Image.BICUBIC, center=(256, 256))
    i.im.paste(Image.new("RGBA", (N, N), hx("#5b3410")), (0, 0), hh.filter(ImageFilter.MaxFilter(13)))
    i.im.paste(grad("#d19a5b", "#8a5a2b"), (0, 0), hh)
    hd = Image.new("L", (N, N), 0)
    ImageDraw.Draw(hd).rounded_rectangle((90, 70, 390, 190), 26, fill=255)
    hd = hd.rotate(-38, resample=Image.BICUBIC, center=(256, 256))
    i.im.paste(Image.new("RGBA", (N, N), hx("#1e293b")), (0, 0), hd.filter(ImageFilter.MaxFilter(15)))
    i.im.paste(grad("#d3dbe6", "#64748b"), (0, 0), hd)
    i.shine(hd, 90)
    i.save("hammer")


def icon_sparkle():
    i = Ic()

    def f(d):
        c = 256
        pts = []
        for k in range(8):
            a = math.radians(k * 45 - 90)
            r = 230 if k % 2 == 0 else 62
            pts.append((c + r * math.cos(a), c + r * math.sin(a)))
        d.polygon(pts, fill=255)
    m = i.fill(f, "#fff3a8", "#ffc21a", "#b07a05")
    i.shine(m, 90)
    d = ImageDraw.Draw(i.im)
    d.polygon([(400, 70), (418, 118), (466, 136), (418, 154), (400, 202), (382, 154), (334, 136), (382, 118)], fill=hx("#ffffff"))
    i.save("sparkle")


def icon_boom():
    i = Ic()

    def f(d):
        pts = []
        for k in range(24):
            a = math.radians(k * 15 - 90)
            r = 240 if k % 2 == 0 else 150
            pts.append((256 + r * math.cos(a), 256 + r * math.sin(a)))
        d.polygon(pts, fill=255)
    m = i.fill(f, "#ffd36b", "#ef4a1a", "#7a1d05")
    i.shine(m)
    i.fill(lambda d: d.ellipse((150, 150, 362, 362), fill=255), "#fff3b0", "#ffb020", "#b0560a", 6)
    i.save("boom")


def icon_check():
    i = Ic()
    m = i.fill(lambda d: d.ellipse((30, 30, 482, 482), fill=255), "#6ff0ac", "#16a34a", "#0a5c2b")
    i.shine(m)
    d = ImageDraw.Draw(i.im)
    d.line([(140, 270), (225, 355), (375, 175)], fill=hx("#ffffff"), width=56, joint="curve")
    for p in ((140, 270), (375, 175)):
        d.ellipse((p[0] - 28, p[1] - 28, p[0] + 28, p[1] + 28), fill=hx("#ffffff"))
    i.save("check")


def icon_cross():
    i = Ic()
    m = i.fill(lambda d: d.ellipse((30, 30, 482, 482), fill=255), "#ff9a9a", "#dc2626", "#7a1010")
    i.shine(m)
    d = ImageDraw.Draw(i.im)
    d.line([(170, 170), (342, 342)], fill=hx("#ffffff"), width=52)
    d.line([(342, 170), (170, 342)], fill=hx("#ffffff"), width=52)
    for p in ((170, 170), (342, 342), (342, 170), (170, 342)):
        d.ellipse((p[0] - 26, p[1] - 26, p[0] + 26, p[1] + 26), fill=hx("#ffffff"))
    i.save("cross")


def icon_clock():
    i = Ic()
    m = i.fill(lambda d: d.ellipse((30, 30, 482, 482), fill=255), "#ffe58a", "#f59e0b", "#8a5207")
    i.shine(m)
    i.fill(lambda d: d.ellipse((80, 80, 432, 432), fill=255), "#ffffff", "#e8edf5", "#b07a05", 4)
    d = ImageDraw.Draw(i.im)
    d.line([(256, 256), (256, 130)], fill=hx("#1e293b"), width=26)
    d.line([(256, 256), (350, 300)], fill=hx("#1e293b"), width=26)
    d.ellipse((234, 234, 278, 278), fill=hx("#ef4444"))
    i.save("clock")


def icon_game():
    i = Ic()
    m = i.fill(lambda d: (rr(d, (30, 140, 482, 400), 110), d.ellipse((60, 250, 200, 460), fill=255), d.ellipse((312, 250, 452, 460), fill=255)),
               "#8aa9ff", "#3b4fe0", "#16206b")
    i.shine(m, 90)
    d = ImageDraw.Draw(i.im)
    d.rounded_rectangle((110, 232, 210, 262), 10, fill=hx("#ffffff"))
    d.rounded_rectangle((145, 197, 175, 297), 10, fill=hx("#ffffff"))
    d.ellipse((330, 210, 378, 258), fill=hx("#ffd24a"))
    d.ellipse((384, 250, 432, 298), fill=hx("#ff6b6b"))
    i.save("game")


def icon_bolt():
    i = Ic()
    m = i.fill(lambda d: d.polygon([(300, 20), (110, 290), (232, 290), (190, 492), (400, 200), (270, 200)], fill=255),
               "#fff08a", "#f5a70a", "#8a5207")
    i.shine(m, 100)
    i.save("bolt")


def icon_wallet():
    i = Ic()
    i.fill(lambda d: rr(d, (50, 120, 462, 420), 44), "#7ee0c3", "#0f9d78", "#075a45")
    m = i.fill(lambda d: rr(d, (50, 170, 462, 440), 44), "#9af0d6", "#12b58a", "#075a45")
    i.shine(m)
    i.fill(lambda d: rr(d, (320, 270, 480, 350), 30), "#ffe58a", "#f5a70a", "#8a5207", 6)
    d = ImageDraw.Draw(i.im)
    d.ellipse((360, 292, 400, 332), fill=hx("#8a5207"))
    i.save("wallet")


def icon_chart():
    i = Ic()
    for k, (x, h, c) in enumerate(((60, 170, ("#8aa9ff", "#3b4fe0")), (190, 270, ("#a2f0c8", "#16a34a")), (320, 380, ("#ffe58a", "#f59e0b")))):
        m = i.fill(lambda d, x=x, h=h: rr(d, (x, 450 - h, x + 120, 450), 22), c[0], c[1], "#1e293b", 8)
        i.shine(m, 70)
    i.save("chart")


def icon_ruby():
    i = Ic()
    m = i.fill(lambda d: d.polygon([(130, 110), (382, 110), (470, 220), (256, 470), (42, 220)], fill=255), "#ff8fb0", "#d6245f", "#6e0c30")
    i.shine(m, 90)
    d = ImageDraw.Draw(i.im)
    for a, b in (((42, 220), (470, 220)), ((130, 110), (190, 220)), ((382, 110), (322, 220)), ((190, 220), (256, 470)), ((322, 220), (256, 470))):
        d.line([a, b], fill=hx("#ffffff", 110), width=8)
    i.save("gem")


def main():
    icon_star(); icon_gift(); icon_ticket(); icon_trophy()
    icon_medal("medal1", "#ffe066", "#f59e0b", "#7a4a05", "1")
    icon_medal("medal2", "#f1f5f9", "#94a3b8", "#334155", "2")
    icon_medal("medal3", "#f5b07a", "#b45f1e", "#5a2a08", "3")
    icon_user(); icon_users(); icon_gear(); icon_trash(); icon_upload(); icon_hammer()
    icon_sparkle(); icon_boom(); icon_check(); icon_cross(); icon_clock(); icon_game()
    icon_bolt(); icon_wallet(); icon_chart(); icon_ruby()
    print("icons:", len(os.listdir(OUT)))


if __name__ == "__main__":
    main()
