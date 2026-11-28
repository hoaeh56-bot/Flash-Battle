"""Обложки NFT-подарков: assets/nft/<key>.jpg (запасные картинки, пока грузится анимация) и assets/cases/nft.jpg."""
import os
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import make_gift_art as mg  # noqa: E402

ITEMS = [("wreath", "Wreath", "rare"), ("pendant", "Pendant", "epic"),
         ("durovcap", "Durov's Cap", "legend"), ("pepe", "Pepe", "mythic")]
FONT = os.path.join(ROOT, "tools", "DejaVuSans-Bold.ttf")


def glow_gift(bg, g, col, xy):
    glow = Image.new("RGBA", bg.size, (0, 0, 0, 0))
    a = Image.new("L", bg.size, 0)
    a.paste(g.split()[3], xy)
    glow.paste(Image.new("RGBA", bg.size, mg.hx(col) + (170,)), (0, 0), a.filter(ImageFilter.GaussianBlur(24)))
    out = Image.alpha_composite(bg, glow)
    out.alpha_composite(g, xy)
    return out


def frame(key, size):
    """Кадр анимации (tools/frames/<key>.png, снят из assets/lottie), иначе картинка-подарок."""
    f = os.path.join(ROOT, "tools", "frames", key + ".png")
    if os.path.exists(f):
        return Image.open(f).convert("RGBA").resize((size, size), Image.LANCZOS)
    return mg.gift_img(size)


def main():
    os.makedirs(os.path.join(ROOT, "assets", "nft"), exist_ok=True)
    f = ImageFont.truetype(FONT, 26)
    for key, name, r in ITEMS:
        col = mg.RCOL[r]
        bg = glow_gift(mg.background(col, r).convert("RGBA"), frame(key, 250), col, ((mg.SZ - 250) // 2, 22))
        d = ImageDraw.Draw(bg)
        w = d.textlength(name, font=f)
        d.text(((mg.SZ - w) / 2, 304), name, font=f, fill=(255, 255, 255, 235))
        bg.convert("RGB").save(os.path.join(ROOT, "assets", "nft", key + ".jpg"), quality=90)
    # обложка кейса: четыре подарка на фиолетовом свечении
    bg = mg.background("#8b5cf6", "epic").convert("RGBA")
    for key, x, y, sz in (("wreath", 8, 150, 150), ("pendant", 202, 150, 150), ("durovcap", 40, 36, 150), ("pepe", 160, 26, 175)):
        bg = glow_gift(bg, frame(key, sz), "#8b5cf6", (x, y))
    d = ImageDraw.Draw(bg)
    f2 = ImageFont.truetype(FONT, 34)
    t = "NFT"
    d.text(((mg.SZ - d.textlength(t, font=f2)) / 2, 298), t, font=f2, fill=(255, 255, 255, 240))
    bg.convert("RGB").save(os.path.join(ROOT, "assets", "cases", "nft.jpg"), quality=90)
    print("ok")


if __name__ == "__main__":
    main()
