"""Выкачивает каталог подарков Flashgram: ID, цена, эмодзи, имя набора стикеров и ВСЕ поля, где может лежать название.
Запуск (с включённым VPN, если он нужен для доступа к серверу):   python tools/dump_gifts.py
Результат:
  gifts_names.txt  строки «ID | Название | Цена», их можно вставить в админке: Подарки -> «Названия и цены списком»
  gifts_raw.json   полный ответ сервера (токена в нём нет), его можно прислать, чтобы настроить названия автоматически
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

NAME_KEYS = ("title", "name", "caption", "label", "text", "description")


def rows_from(raw, emoji_names=None, price=None):
    emoji_names = emoji_names or {}
    out = []
    for g in raw:
        if not isinstance(g, dict):
            continue
        if isinstance(g.get("gift"), dict):
            g = {**g["gift"], **{k: v for k, v in g.items() if k != "gift"}}
        gid = g.get("id") or g.get("gift_id")
        if gid is None:
            continue
        st = g.get("sticker") if isinstance(g.get("sticker"), dict) else {}
        emoji = (st.get("emoji") or g.get("emoji") or "").replace("\ufe0f", "")
        found = {k: g[k].strip() for k in NAME_KEYS if isinstance(g.get(k), str) and g[k].strip()}
        found.update({"sticker." + k: st[k].strip() for k in ("set_name", "title", "name") if isinstance(st.get(k), str) and st[k].strip()})
        real = next((v for k, v in found.items() if not k.startswith("sticker.")), "")   # настоящее название от сервера
        title = real or emoji_names.get(emoji) or found.get("sticker.set_name") or emoji or "?"
        out.append({"id": str(gid), "stars": price(g) if price else 0, "emoji": emoji,
                    "title": title, "found": found, "keys": sorted(g.keys())})
    out.sort(key=lambda r: (r["stars"], r["id"]))
    return out


def run(cfg, call=None, out_dir=BASE):
    import gifts
    call = call or gifts._call
    r = call(cfg["BOT_TOKEN"], "getAvailableGifts")
    raw = r.get("gifts", []) if isinstance(r, dict) else (r or [])
    with open(os.path.join(out_dir, "gifts_raw.json"), "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=1)
    rows = rows_from(raw, gifts.EMOJI_NAMES, gifts._price)
    with open(os.path.join(out_dir, "gifts_names.txt"), "w", encoding="utf-8") as f:
        for x in rows:
            f.write(f"{x['id']} | {x['title']} | {x['stars']}\n")
    return rows, raw


def main():
    import bot
    cfg = bot.ensure_config()
    bot.configure_api(cfg)
    try:
        rows, raw = run(cfg)
    except Exception as e:
        print(f"❌ Не удалось получить подарки: {e}")
        print(f"   Адрес API: {cfg.get('API_URL')}. Проверь VPN, токен и адрес в .env и запусти снова.")
        sys.exit(1)
    print(f"✅ Подарков получено: {len(rows)}\n")
    print(f"{'ЦЕНА':>6}  {'ЭМОДЗИ':<4} {'ID':<22} НАЗВАНИЕ (откуда взято)")
    for x in rows:
        src = ", ".join(f"{k}={v}" for k, v in x["found"].items()) or "в ответе названия нет, взято по эмодзи"
        print(f"{x['stars']:>6}  {x['emoji']:<4} {x['id']:<22} {x['title']}  ({src})")
    keys = sorted({k for x in rows for k in x["keys"]})
    named = sum(1 for x in rows if x["found"])
    print(f"\nПоля подарка в ответе: {', '.join(keys)}")
    print(f"Названия пришли с сервера у {named} из {len(rows)} подарков.")
    print("\nФайлы рядом с ботом: gifts_names.txt (для админки) и gifts_raw.json (полный ответ).")


if __name__ == "__main__":
    main()
