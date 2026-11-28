"""Flashgram Bot API: каталог подарков (getAvailableGifts), баланс бота (getMyStarBalance), вывод звёзд (withdrawStarBalance).
Отправки подарков (sendGift) в проекте нет.
Анимированные стикеры (.tgs = gzip-Lottie) распаковываются в assets/lottie/fg/<имя>.json и играются в mini app."""
import gzip
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
IMG_DIR = os.path.join(BASE, "assets", "gifts", "fg")
LOT_DIR = os.path.join(BASE, "assets", "lottie", "fg")

FORMATS = {}
EMOJI_NAMES = {      # запасные названия по эмодзи, если API Flashgram не прислал название
    "❤": "Heart", "💝": "Heart Box", "💖": "Sparkling Heart", "🧸": "Teddy Bear", "🐻": "Bear", "🌹": "Rose", "🎁": "Gift",
    "🎂": "Cake", "💐": "Bouquet", "🚀": "Rocket", "🍾": "Champagne", "🏆": "Trophy", "💍": "Ring", "💎": "Diamond",
    "🎄": "Christmas Tree", "🎃": "Pumpkin", "🎆": "Party Sparkler", "🕯": "Happy B-Day", "🍼": "Pacifier", "🍀": "Lucky Clover",
    "🔔": "Bell", "🧁": "Cupcake", "🍭": "Lollipop", "⭐": "Star", "🌟": "Shining Star", "👑": "Crown", "🔥": "Flame",
    "🎈": "Balloon", "🎉": "Party Popper", "🥂": "Cheers", "💌": "Love Letter", "🌸": "Blossom", "🦄": "Unicorn",
    "🐱": "Cat", "🐶": "Dog", "🍰": "Cake Slice", "🍫": "Chocolate", "🎮": "Gamepad", "⚽": "Football", "🏀": "Basketball",
    "🎸": "Guitar", "🎩": "Top Hat", "👒": "Hat", "⌚": "Watch", "🔮": "Crystal Ball", "🧿": "Evil Eye", "🌈": "Rainbow", "🍩": "Donut",
}


def name_of(gid):
    return "g" + "".join(c for c in str(gid) if c.isalnum())[:40]


def video_file(gid):
    """Имя видео-стикера (.webm/.mp4) подарка в assets/gifts/fg/ или ''."""
    for ext in (".webm", ".mp4"):
        if os.path.isfile(os.path.join(IMG_DIR, name_of(gid) + ext)):
            return name_of(gid) + ext
    return ""


def _sniff(data, ext=""):
    """Тип файла по содержимому (расширение в file_path бывает пустым или неверным)."""
    if data[:2] == b"\x1f\x8b":
        return "tgs"
    if data[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    if data[4:8] == b"ftyp":
        return "mp4"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:1] == b"{":
        return "json"
    return ext.lstrip(".")


def lottie_exists(gid):
    return os.path.isfile(os.path.join(LOT_DIR, name_of(gid) + ".json"))


def _call(token, method, http="get", params=None):
    from telebot import apihelper
    return apihelper._make_request(token, method, method=http, params=params or {})


def _get_file(token, file_id):
    """(расширение, байты) файла через getFile или (None, None)."""
    import requests
    from telebot import apihelper
    info = _call(token, "getFile", params={"file_id": file_id})
    path = info.get("file_path") if isinstance(info, dict) else None
    if not path:
        return None, None
    r = requests.get(apihelper.FILE_URL.format(token, path), timeout=30)   # SSL настраивает bot.configure_api
    r.raise_for_status()
    return os.path.splitext(path)[1].lower(), r.content


def _save_lottie(raw, name):
    """.tgs (gzip) или чистый json -> assets/lottie/fg/<name>.json. True, если это валидная Lottie-анимация."""
    try:
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict) or "layers" not in data:
            return False
    except Exception:
        return False
    os.makedirs(LOT_DIR, exist_ok=True)
    with open(os.path.join(LOT_DIR, name + ".json"), "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))
    return True


def _save_img(raw, name, ext):
    os.makedirs(IMG_DIR, exist_ok=True)
    fname = f"{name}{ext}"
    with open(os.path.join(IMG_DIR, fname), "wb") as f:
        f.write(raw)
    return fname


def _price(g):
    """Цена подарка в звёздах: ищем по разным названиям поля, в том числе во вложенных объектах."""
    for k in ("star_count", "stars", "star_price", "price_stars", "price", "cost", "amount", "stars_count", "total_amount"):
        v = g.get(k)
        if isinstance(v, dict):
            v = v.get("amount") or v.get("star_count") or v.get("stars")
        if isinstance(v, list) and v and isinstance(v[0], dict):
            v = v[0].get("amount")
        try:
            if v and int(float(v)) > 0:
                return int(float(v))
        except (TypeError, ValueError):
            pass
    for k in ("prices",):
        v = g.get(k)
        if isinstance(v, list) and v and isinstance(v[0], dict) and v[0].get("amount"):
            return int(v[0]["amount"])
    return 0


def fetch_available(token, with_images=True):
    """Все подарки: [{'gift_id','stars','title','img','anim'}]. Картинки -> assets/gifts/fg/, анимации -> assets/lottie/fg/."""
    r = _call(token, "getAvailableGifts")
    raw = r.get("gifts", []) if isinstance(r, dict) else (r or [])
    if not raw:
        _dump(r)
        raise RuntimeError("API вернул пустой список подарков (ответ записан в gifts_debug.json)")
    out = []
    FORMATS.clear()
    for g in raw:
        if not isinstance(g, dict):
            continue
        if isinstance(g.get("gift"), dict):                       # {"gift": {...}, ...}
            g = {**g["gift"], **{k: v for k, v in g.items() if k != "gift"}}
        gid = g.get("id") or g.get("gift_id")
        if gid is None:
            continue
        stars = _price(g)
        st = g.get("sticker") if isinstance(g.get("sticker"), dict) else {}
        emoji = (st.get("emoji") or g.get("emoji") or "").replace("\ufe0f", "")
        title = ""
        for k in ("title", "name", "caption", "label", "text"):
            if isinstance(g.get(k), str) and g[k].strip():
                title = g[k].strip()
                break
        title = title or EMOJI_NAMES.get(emoji) or (f"{emoji} за {stars} ⭐".strip() if emoji else f"Подарок за {stars} ⭐")
        name = name_of(gid)
        img, anim, vid = "", lottie_exists(gid), video_file(gid)
        if with_images:
            thumb = st.get("thumbnail") or st.get("thumb") or {}
            for fid in (st.get("file_id"), thumb.get("file_id")):
                if not fid or (img and (anim or vid)):
                    continue
                try:
                    ext, data = _get_file(token, fid)
                    if not ext and not data:
                        continue
                    kind = _sniff(data, ext)
                    FORMATS[kind] = FORMATS.get(kind, 0) + 1
                    if kind in ("tgs", "json"):
                        anim = anim or _save_lottie(data, name)
                    elif kind in ("webm", "mp4"):
                        if not vid:
                            vid = _save_img(data, name, "." + kind)
                    elif kind in ("webp", "png", "jpg", "jpeg") and not img:
                        img = _save_img(data, name, "." + kind)
                except Exception as e:
                    print(f"подарок {gid}: файл не скачался ({e})")
        out.append({"gift_id": str(gid), "stars": int(stars or 0), "title": str(title)[:40], "img": img, "anim": bool(anim), "vid": vid})
    n_a, n_v = sum(1 for x in out if x["anim"]), sum(1 for x in out if x["vid"])
    print(f" Подарков: {len(out)}, с анимацией Lottie: {n_a}, с видео: {n_v}, без анимации: {len(out) - len([x for x in out if x['anim'] or x['vid']])}; форматы файлов: {dict(FORMATS)}")
    _dump({"formats": FORMATS, "sample": raw[:3]})
    if not any(g["stars"] > 0 for g in out):
        _dump(r)
        raise RuntimeError("в ответе API нет цены подарков (ответ записан в gifts_debug.json)")
    return out


def _dump(r):
    try:
        with open(os.path.join(BASE, "gifts_debug.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def bot_stars(token):
    """Баланс звёзд самого бота (getMyStarBalance) или None."""
    try:
        r = _call(token, "getMyStarBalance")
        if isinstance(r, dict) and "amount" in r:
            return int(r["amount"])
    except Exception as e:
        print("getMyStarBalance:", e)
    return None


def withdraw_stars(token, star_count):
    """Вывод звёзд методом withdrawStarBalance (параметр star_count, минимум 1000). Возвращает сырой ответ API; при ошибке бросает исключение."""
    return _call(token, "withdrawStarBalance", "post", {"star_count": int(star_count)})
