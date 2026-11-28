"""Веб-часть Flash Battle: раздаёт mini app (web/) и JSON API. Только стандартная библиотека."""
import gzip
import hashlib
import hmac
import json
import mimetypes
import os
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, unquote, urlparse

import game

BASE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(BASE, "web")
ASSETS = os.path.join(BASE, "assets")


class Ctx:
    """Связь с ботом: токен для подписи, отправка счетов, уведомления админу."""
    token = ""
    bot_username = ""
    admin_id = 0
    admin_mode = "all"          # all = тестовая админ-панель для всех, owner = только ADMIN_ID
    send_invoice = None         # fn(uid, stars) -> None, бросает исключение при ошибке
    notify_admin = None         # fn(text)
    notify_user = None          # fn(uid, text)
    withdraw_stars = None       # fn(star_count) -> ответ API withdrawStarBalance, при ошибке бросает исключение
    bot_balance = None          # fn() -> int | None (getMyStarBalance)
    fetch_gifts = None          # fn() -> [{'gift_id','stars','title'}]
    webapp_url = ""
    nft = None                  # nftacc.Account (аккаунт Gift Battle) или None


ctx = Ctx()


def sign(uid):
    return hmac.new(ctx.token.encode(), str(uid).encode(), hashlib.sha256).hexdigest()[:32]


def webapp_link(uid, name):
    """Персональная ссылка на mini app: внутри подпись, подделать чужой ID нельзя."""
    base = ctx.webapp_url.rstrip("/")
    return f"{base}/?u={uid}&s={sign(uid)}&n={quote(name or 'Игрок')}"


def is_admin(uid):
    return ctx.admin_mode == "all" or (ctx.admin_id and uid == ctx.admin_id)


# ---------------- каталог ----------------
def img_case(cid):
    return f"/assets/cases/{cid}.jpg"


def img_item(iid):
    it = game.ITEMS.get(iid, {})
    if it.get("lottie"):
        return f"/assets/nft/{it['lottie']}.jpg"
    if it.get("gift_id"):
        if it.get("img"):
            return f"/assets/gifts/fg/{it['img']}"
        return f"/assets/gifts/{it['rarity']}.jpg?g={it['gift_id']}"   # ?g= даёт каждому подарку уникальный src
    return f"/assets/items/{iid.replace('.', '_')}.jpg"


def event_ends():
    p = game.EVENT_PERIOD
    return int(time.time() // p + 1) * p


def catalog():
    items = {i: {"n": it["name"], "r": it["rarity"], "v": it["value"], "c": it["case"],
                 "img": img_item(i), **({"l": f"/assets/lottie/{it['lottie']}.json"} if it.get("lottie") else
                    {"l": f"/assets/lottie/fg/{it['lfg']}.json"} if it.get("lfg") else {}),
                 **({"vid": f"/assets/gifts/fg/{it['vid']}"} if it.get("vid") else {})}
             for i, it in game.ITEMS.items()}
    cases = []
    for cid in game.CASE_ORDER:
        c = game.CASES[cid]
        ch = game.case_chances(cid)
        cases.append({
            "id": cid, "name": c["name"], "cat": c["cat"], "price": c["price"], "img": img_case(cid),
            "badge": game.BADGES.get(cid, ""), "items": c["items"],
            "chances": {i: round(p, 2) for i, p in ch.items()},
            "ends": event_ends() if c["cat"] == "event" else 0,
            "rtp": round(game.expected_value(cid) / (c["price"] or 40) * 100),
        })
    return {
        "items": items, "cases": cases, "cats": game.CATEGORIES,
        "rarities": [{"k": r[0], "name": r[1], "emoji": ""} for r in game.RARITIES],
        "packs": game.TOPUP_PACKS,
        "wd_min": game.WD_MIN,
        "craft": [game.CRAFT_MIN, game.CRAFT_MAX],
        "upg": {"rtp": game.UPGRADE_RTP, "max": game.UPGRADE_MAX, "min": game.UPGRADE_MIN},
        "bot": ctx.bot_username,
        "ver": game.VERSION,
        "ref_bonus": game.REF_BONUS,
    }


def state(uid):
    u = game.user(uid)
    daily_ok, daily_wait, _ = game.free_status(uid, "daily")
    welcome_ok, _, _ = game.free_status(uid, "welcome")
    bonus_wait = max(0, int(u["last_bonus"] + game.DAY - time.time())) if u["last_bonus"] else 0
    return {
        "me": {"id": uid, "name": u["name"], "balance": u["balance"], "opened": u["opened"],
               "streak": u["streak"], "refs": u["refs"], "best": u["best_item"],
               "joined": u["joined"], "place": game.place(uid),
               "inv_value": game.inv_value(uid)},
        "inv": [{"id": i, "q": q} for i, q in game.inv_list(uid)],
        "feed": game.feed_recent(20),
        "free": {"daily": {"ok": daily_ok, "wait": daily_wait}, "welcome": {"ok": welcome_ok}},
        "bonus": {"ok": bonus_wait == 0, "wait": bonus_wait, "streak": u["streak"]},
        "admin": is_admin(uid),
        "ref_link": f"https://t.me/{ctx.bot_username}?start=ref_{uid}" if ctx.bot_username else "",
    }


# ---------------- админ-панель ----------------
def _gifts_sync():
    if not ctx.fetch_gifts:
        raise RuntimeError("API подарков недоступен")
    gifts = ctx.fetch_gifts()
    for g in gifts:
        game.gift_save(g["gift_id"], g["stars"], g["title"], g.get("img", ""))
    game.rebuild_gift_case()
    return len(gifts)


def _do_withdraw(wid, uid, stars, who):
    """Вызывает withdrawStarBalance(star_count). Успех = API ответил без ошибки. Неудача: звёзды возвращаются, ответ пишется в журнал."""
    print(f"[вывод #{wid}] {who} ({uid}): withdrawStarBalance(star_count={stars}) ...")
    try:
        resp = ctx.withdraw_stars(stars)
        ok, text = True, json.dumps(resp, ensure_ascii=False) if not isinstance(resp, str) else resp
    except Exception as e:
        traceback.print_exc()
        ok, text = False, str(e)
    print(f"[вывод #{wid}] {'OK' if ok else 'ОШИБКА'}: {text[:300]}")
    game.wd_finish(wid, ok, text)
    msg = (f"{'✅' if ok else '❌'} Вывод #{wid}: {who} ({uid}), {stars} ⭐ — "
           f"{'API принял' if ok else 'ошибка API, звёзды возвращены'}\nОтвет: {text[:200]}")
    if ctx.notify_admin and uid:
        try:
            ctx.notify_admin(msg)
        except Exception:
            pass
    if uid and ctx.notify_user:
        try:
            ctx.notify_user(uid, f"✅ Вывод {stars} ⭐ оформлен (заявка #{wid})." if ok else
                            f"❌ Вывод {stars} ⭐ не удался, звёзды вернулись на баланс.")
        except Exception:
            pass
    if ok:
        return {"ok": True, "id": wid, "stars": stars, "resp": text[:200]}
    return {"ok": False, "id": wid, "error": f"Flashgram не принял вывод: {text[:160]}. Звёзды возвращены.", "resp": text[:200]}


# ---------------- вывод NFT ----------------
_nft_lock = threading.Lock()


def _nft_public(g):
    return {k: g.get(k) for k in ("id", "title", "num", "model", "backdrop", "symbol", "colors", "model_rare", "total", "anim")}


def nft_deliver(w, gift):
    """Отправляет gift игроку по заявке w (уже claimed). Возвращает True/False; все исходы фиксируются в БД и сообщаются игроку."""
    uid, wid = w["uid"], w["id"]
    uname = w.get("username") or game.get_username(uid)
    title = f"{gift['title']} #{gift['num']}"
    detail = ", ".join(x for x in (gift.get("model"), gift.get("backdrop")) if x)
    print(f"[NFT #{wid}] {title} ({detail}) -> {uid} @{uname}")
    try:
        ctx.nft.transfer(gift, uid, uname)
    except LookupError as e:
        game.nft_finish(wid, False, str(e))
        _notify(uid, f"❌ NFT не отправлен: {e}. Предмет вернулся в инвентарь. Напиши боту /start и укажи @username в профиле.")
        return False
    except Exception as e:
        traceback.print_exc()
        msg = f"{type(e).__name__}: {e}"
        game.nft_finish(wid, False, msg, requeue=False)
        _notify(uid, f"❌ Не удалось отправить NFT ({msg[:120]}). Предмет вернулся в инвентарь.")
        if ctx.notify_admin:
            try:
                ctx.notify_admin(f"❌ NFT #{wid} ({title}) игроку {uid}: {msg[:300]}")
            except Exception:
                pass
        return False
    game.nft_finish(wid, True, "", f"{title}; {detail}")
    _notify(uid, f"🎁 NFT {title} ({detail}) отправлен на твой аккаунт!")
    if ctx.notify_admin:
        try:
            ctx.notify_admin(f"🎁 NFT #{wid}: {title} → {uid} @{uname}")
        except Exception:
            pass
    return True


def _notify(uid, text):
    if ctx.notify_user and uid:
        try:
            ctx.notify_user(uid, text)
        except Exception:
            pass


def nft_process_queue():
    """Идёт по очереди (FIFO) и отдаёт подарки, которые появились на аккаунте. Возвращает сколько выдано."""
    if not ctx.nft or not ctx.nft.authorized:
        return 0
    with _nft_lock:
        rows = game.nft_queue(100)
        if not rows:
            return 0
        try:
            stock = ctx.nft.stock(force=True)
        except Exception as e:
            print(f"[NFT] склад недоступен: {e}")
            return 0
        n, used = 0, set()
        for r in rows:
            cand = [g for g in game.nft_match(r["item"], stock, r["want_model"]) if g["id"] not in used]
            cand = [g for g in cand if not g.get("can_at") or g["can_at"] <= time.time()]
            if not cand:
                continue
            w = game.nft_claim(r["id"])
            if not w:
                continue
            g = cand[0]
            used.add(g["id"])
            if nft_deliver(w, g):
                n += 1
        return n


def nft_worker(interval=30):
    while True:
        time.sleep(interval)
        try:
            nft_process_queue()
        except Exception:
            traceback.print_exc()


def nft_request(uid, item, gift_id):
    """Заявка игрока: если подарок выбран и есть в наличии, отправляем сразу; иначе встаём в очередь."""
    if not ctx.nft:
        return {"ok": False, "error": "Вывод NFT пока не подключён"}
    if not ctx.nft.authorized:
        return {"ok": False, "error": "Вывод NFT временно недоступен"}
    if not game.get_username(uid):
        return {"ok": False, "error": "Нужен @username: задай его в настройках Flashgram и напиши боту /start"}
    with _nft_lock:
        try:
            stock = ctx.nft.stock()
        except Exception as e:
            return {"ok": False, "error": f"Склад NFT недоступен: {e}"[:200]}
        cand = game.nft_match(item, stock)
        gift = next((g for g in cand if g["id"] == str(gift_id)), None) if gift_id else None
        if gift_id and not gift:
            return {"ok": False, "error": "Этот NFT уже забрали, выбери другой", "stale": True}
        add = game.nft_add(uid, item)
        if not add["ok"]:
            return add
        wid = add["id"]
        if not gift:
            return {"ok": True, "queued": True, "id": wid,
                    "message": "Подождите, пока NFT появится в наличии. Ты в очереди, пришлём сообщение, когда он будет отправлен."}
        w = game.nft_claim(wid)
        ok = nft_deliver(w, gift)
        if ok:
            return {"ok": True, "sent": True, "id": wid, "message": "NFT отправлен на твой аккаунт!"}
        row = next((x for x in game.nft_list(uid, 5) if x["id"] == wid), {})
        return {"ok": False, "error": row.get("note") or "Не удалось отправить, предмет возвращён"}


def admin_api(uid, d):
    _CATC[0] = 0          # любое действие админа сбрасывает кэш каталога
    a = d.get("action")
    try:
        target = int(d.get("target") or uid)
    except (TypeError, ValueError):
        return {"ok": False, "error": "Неверный ID игрока"}
    if a == "stats":
        bb = ctx.bot_balance() if ctx.bot_balance else None
        bot_bal = {"amount": bb, "src": "api"} if bb is not None else {"amount": game.estimate_bot_stars(), "src": "est"}
        return {"ok": True, "stats": game.stats(), "gifts": len(game.gifts_list()), "bot_balance": bot_bal,
                "series": game.series(7), "top": game.players_top(5), "settings": game.settings_get()}
    if a == "nft_status":
        return {"ok": True, "status": ctx.nft.status() if ctx.nft else {"configured": False, "error": "GB_API_ID/GB_API_HASH не заданы"},
                "queue": game.nft_queue(100), "review": game.nft_queue(50, "review"), "recent": game.nft_list(None, 30)}
    if a == "nft_stock":
        if not ctx.nft:
            return {"ok": False, "error": "Аккаунт Gift Battle не подключён"}
        try:
            return {"ok": True, "stock": [_nft_public(g) for g in ctx.nft.stock(force=True)]}
        except Exception as e:
            return {"ok": False, "error": str(e)[:200]}
    if a == "nft_bind":
        try:
            stock = ctx.nft.stock() if ctx.nft else []
        except Exception as e:
            return {"ok": False, "error": str(e)[:200]}
        g = next((x for x in stock if x["id"] == str(d.get("gift"))), None)
        toks = game.nft_bind(str(d.get("item")), g) if g else None
        return {"ok": bool(toks), "tokens": toks or [], "error": "" if toks else "Подарок не найден на складе"}
    if a == "nft_unbind":
        game.nft_unbind(str(d.get("item")))
        return {"ok": True}
    if a == "nft_run":
        return {"ok": True, "sent": nft_process_queue()}
    if a == "nft_cancel":
        return {"ok": game.nft_cancel(int(d.get("id", 0)))}
    if a == "nft_resolve":
        return {"ok": game.nft_resolve(int(d.get("id", 0)), bool(d.get("delivered")))}
    if a == "player_info":
        info = game.player_info(target)
        return {"ok": True, "info": info} if info else {"ok": False, "error": "Игрок не найден"}
    if a == "top_players":
        return {"ok": True, "list": game.players_top(30)}
    if a == "payments_full":
        return {"ok": True, **game.payments_summary(100)}
    if a == "payments":
        return {"ok": True, "list": game.payments_recent(40)}
    if a == "settings":
        return {"ok": True, "settings": game.settings_get()}
    if a == "settings_set":
        if not game.settings_set(str(d.get("key")), d.get("value", 0)):
            return {"ok": False, "error": "Неизвестная настройка"}
        return {"ok": True, "settings": game.settings_get()}
    if a == "settings_reset":
        game.settings_reset()
        return {"ok": True, "settings": game.settings_get()}
    if a == "promos":
        return {"ok": True, "list": game.promo_list()}
    if a == "promo_add":
        if not game.promo_add(str(d.get("code", "")), int(d.get("amount", 0)), int(d.get("max_uses", 0) or 0)):
            return {"ok": False, "error": "Нужны код и сумма больше нуля"}
        return {"ok": True, "list": game.promo_list()}
    if a == "promo_del":
        game.promo_del(str(d.get("code", "")))
        return {"ok": True, "list": game.promo_list()}
    if a == "banned":
        return {"ok": True, "list": game.banned_list()}
    if a == "ban":
        if target == uid:
            return {"ok": False, "error": "Себя блокировать нельзя"}
        game.ban(target, str(d.get("reason", "")))
        return {"ok": True}
    if a == "unban":
        game.unban(target)
        return {"ok": True}
    if a == "give_all":
        amount = int(d.get("amount", 0))
        if amount <= 0 or amount > 100000:
            return {"ok": False, "error": "Сумма от 1 до 100 000"}
        return {"ok": True, "count": game.give_all(amount)}
    if a == "players":
        return {"ok": True, "list": game.players(str(d.get("q", "")))}
    if a == "add":
        game.add_balance(target, int(d.get("amount", 0)))
    elif a == "set":
        game.admin_set_balance(target, int(d.get("amount", 0)))
    elif a == "give":
        if not game.admin_give_item(target, str(d.get("item")), int(d.get("qty", 1))):
            return {"ok": False, "error": "Нет такого предмета"}
    elif a == "give_case":
        cid = str(d.get("case"))
        if cid not in game.CASES:
            return {"ok": False, "error": "Нет такого кейса"}
        for i in game.CASES[cid]["items"]:
            game.admin_give_item(target, i, 1)
    elif a == "clear_inv":
        game.admin_clear_inv(target)
    elif a == "reset":
        game.admin_reset_timers(target)
    elif a == "contest_add":
        game.contest_add(str(d.get("title", "Конкурс"))[:40], int(d.get("prize", 100)), float(d.get("hours", 1)))
    elif a == "contest_draw":
        game.contest_draw_now(int(d.get("id", 0)))
    elif a == "wd_list":
        return {"ok": True, "list": game.wd_list(None, 60), "min": game.WD_MIN}
    elif a == "wd_test":
        # тест метода из админки: баланс игроков не трогается, показываем сырой ответ API. Реально выводит звёзды бота,
        # поэтому доступно только владельцу (ADMIN_ID), даже при ADMIN_PANEL=all
        if not (ctx.admin_id and uid == ctx.admin_id):
            return {"ok": False, "error": "Тест вывода доступен только владельцу (ADMIN_ID)"}
        if not ctx.withdraw_stars:
            return {"ok": False, "error": "Вывод недоступен"}
        n = int(d.get("amount") or game.WD_MIN)
        p = game.wd_begin(0, n)
        if not p["ok"]:
            return p
        return _do_withdraw(p["id"], 0, n, "админ-тест")
    elif a == "bal_check":
        try:
            from gifts import _call
            raw = _call(ctx.token, "getMyStarBalance")
            return {"ok": True, "raw": str(raw)[:300]}
        except Exception as e:
            return {"ok": False, "error": str(e)[:300]}
    elif a == "gifts":
        import gifts as _g
        lst = []
        for g in game.gifts_list():
            gid = g["gift_id"]
            g["lot"] = f"/assets/lottie/fg/{_g.name_of(gid)}.json" if _g.lottie_exists(gid) else ""
            g["vid"] = f"/assets/gifts/fg/{_g.video_file(gid)}" if _g.video_file(gid) else ""
            g["pic"] = f"/assets/gifts/fg/{g['img']}" if g.get("img") else ""
            g["bad"] = g["stars"] > game.GIFT_MAX_STARS
            lst.append(g)
        return {"ok": True, "list": lst, "anim": sum(1 for i in game.ITEMS.values() if i.get("lfg") or i.get("vid"))}
    elif a == "gift_active":
        game.gift_set_active(str(d.get("gift_id")), bool(d.get("active")))
        return {"ok": True}
    elif a == "gifts_sync":
        try:
            n = _gifts_sync()
        except Exception as e:
            return {"ok": False, "error": f"Не удалось получить подарки из Flashgram: {e}"}
        return {"ok": True, "count": n, "list": game.gifts_list()}
    elif a == "gift_add":
        gid = str(d.get("gift_id", "")).strip()
        if not gid or int(d.get("stars", 0)) <= 0:
            return {"ok": False, "error": "Нужны ID подарка и цена"}
        game.gift_save(gid, int(d.get("stars")), str(d.get("title", ""))[:40])
        game.rebuild_gift_case()
        return {"ok": True, "list": game.gifts_list()}
    elif a == "gift_edit":
        if int(d.get("stars", 0)) <= 0:
            return {"ok": False, "error": "Нужна цена больше нуля"}
        game.gift_edit(str(d.get("gift_id")), str(d.get("title", "")), int(d.get("stars")))
        return {"ok": True, "list": game.gifts_list()}
    elif a == "gifts_bulk":
        rows = []
        for line in str(d.get("text", "")).splitlines():
            parts = [p.strip() for p in line.replace("\t", "|").replace(";", "|").split("|")]
            if len(parts) >= 3 and parts[2].replace(" ", "").isdigit() and int(parts[2].replace(" ", "")) > 0:
                rows.append((parts[0], parts[1], int(parts[2].replace(" ", ""))))
        return {"ok": True, "count": game.gifts_bulk(rows), "list": game.gifts_list()}
    elif a == "gift_del":
        game.gift_remove(str(d.get("gift_id")))
        return {"ok": True, "list": game.gifts_list()}
    elif a == "grules":
        return {"ok": True, "rules": game.gift_rules_report()}
    elif a == "grule_save":
        tokens = [w.strip() for w in str(d.get("match", "")).replace(";", ",").split(",") if w.strip()]
        ids = [w for w in tokens if w.isdigit() and len(w) >= 6]          # длинные числа = ID подарков
        words = [w for w in tokens if w not in ids]
        if not tokens:
            return {"ok": False, "error": "Впиши слова из названия подарка или его ID"}
        rule = {"match": words}
        if ids:
            rule["ids"] = ids
        if d.get("hide"):
            rule["hide"] = True
        else:
            if str(d.get("name", "")).strip():
                rule["name"] = str(d["name"]).strip()[:40]
            if int(d.get("stars") or 0) > 0:
                rule["stars"] = int(d["stars"])
            if "name" not in rule and "stars" not in rule:
                return {"ok": False, "error": "Нужно новое название, цена или «скрыть»"}
        rules = game.gift_rules_load()
        i = d.get("i")
        if i is not None and str(i).isdigit() and int(i) < len(rules):
            rules[int(i)] = rule
        else:
            rules.insert(0, rule)
        game.gift_rules_save(rules)
        game.rebuild_gift_case()
        return {"ok": True, "rules": game.gift_rules_report(), "list": game.gifts_list()}
    elif a == "grule_del":
        rules = game.gift_rules_load()
        i = int(d.get("i", -1))
        if 0 <= i < len(rules):
            gone = rules.pop(i)
            game.gift_rules_save(rules)
            if gone.get("hide"):   # скрытые правилом подарки снова становятся видимыми
                game.gifts_unhide(gone.get("match", []), gone.get("ids", []))
            game.rebuild_gift_case()
        return {"ok": True, "rules": game.gift_rules_report(), "list": game.gifts_list()}
    elif a == "broadcast":
        text = str(d.get("text", "")).strip()[:500]
        if not text or not ctx.notify_user:
            return {"ok": False, "error": "Пустой текст"}
        sent = 0
        for u in game.all_user_ids():
            try:
                ctx.notify_user(u, text)
                sent += 1
            except Exception:
                pass
            time.sleep(0.05)
        return {"ok": True, "sent": sent}
    else:
        return {"ok": False, "error": "Неизвестное действие"}
    return {"ok": True, "balance": game.user(target)["balance"]}


# ---------------- API ----------------
def as_src(raw):
    out = {}
    for k, v in (raw or {}).items():
        try:
            q = int(v)
        except (TypeError, ValueError):
            continue
        if q > 0:
            out[str(k)] = q
    return out


_CATC = [0, None]


def api(uid, name, path, d):
    if game.is_banned(uid) and not is_admin(uid):
        return {"ok": False, "error": "Аккаунт заблокирован"}
    if path == "/api/catalog":
        now = time.time()
        if now - _CATC[0] > 10 or not _CATC[1]:      # каталог считается заметно дольше остальных запросов, на телефоне кэшируем на 10 секунд
            _CATC[:] = [now, catalog()]
        return _CATC[1]
    if path == "/api/state":
        return state(uid)

    if path == "/api/open":
        r = game.open_cases(uid, str(d.get("case")), int(d.get("n", 1)))
        if not r["ok"]:
            return {"ok": False, "error": r["error"]}
        return {"ok": True, "drops": r["drops"], "cost": r["cost"], "balance": r["balance"]}

    if path == "/api/demo":
        cid = str(d.get("case"))
        if cid not in game.CASES:
            return {"ok": False, "error": "Нет такого кейса"}
        return {"ok": True, "item": game.roll(cid)}

    if path == "/api/sell":
        iid = str(d.get("item"))
        if iid not in game.ITEMS:
            return {"ok": False, "error": "Нет такого предмета"}
        qty = d.get("qty")
        gain = game.sell(uid, iid, None if qty is None else int(qty))
        return {"ok": True, "gain": gain, "balance": game.user(uid)["balance"]}

    if path == "/api/sell_many":
        gain = 0
        for iid, q in as_src(d.get("items")).items():
            if iid in game.ITEMS:
                gain += game.sell(uid, iid, q)
        return {"ok": True, "gain": gain, "balance": game.user(uid)["balance"]}

    if path == "/api/sell_all":
        mode = d.get("mode", "all")
        if mode == "dupes":
            gain = game.sell_dupes(uid)
        elif mode in game.RKEYS:
            gain = game.sell_rarity(uid, mode)
        else:
            gain = sum(game.sell(uid, i, q) for i, q in game.inv_list(uid))
        return {"ok": True, "gain": gain, "balance": game.user(uid)["balance"]}

    if path == "/api/bonus":
        ok, coins, streak, wait = game.daily_bonus(uid)
        return {"ok": ok, "gain": coins, "streak": streak, "wait": wait,
                "balance": game.user(uid)["balance"]}

    if path == "/api/promo":
        res = game.use_promo(uid, str(d.get("code", "")))
        if res is None:
            return {"ok": False, "error": "Такого промокода нет"}
        if res == 0:
            return {"ok": False, "error": "Промокод уже использован"}
        if res == -1:
            return {"ok": False, "error": "Лимит активаций промокода исчерпан"}
        return {"ok": True, "gain": res, "balance": game.user(uid)["balance"]}

    if path == "/api/upgrade":
        r = game.upgrade(uid, as_src(d.get("src")), int(d.get("add", 0) or 0), str(d.get("target")))
        return r

    if path == "/api/craft":
        return game.craft_mix(uid, as_src(d.get("src")))

    if path == "/api/feed":
        return {"ok": True, "feed": game.feed_recent(20)}

    if path == "/api/starwd":
        if not ctx.withdraw_stars:
            return {"ok": False, "error": "Вывод недоступен"}
        p = game.wd_begin(uid, d.get("stars"))
        if not p["ok"]:
            return p
        r = _do_withdraw(p["id"], uid, p["stars"], name)
        r["balance"] = game.user(uid)["balance"]
        return r

    if path == "/api/nft_stock":
        item = str(d.get("item"))
        if item not in game.ITEMS:
            return {"ok": False, "error": "Нельзя вывести"}
        if not ctx.nft or not ctx.nft.authorized:
            return {"ok": True, "enabled": False, "stock": [], "username": game.get_username(uid)}
        try:
            stock = game.nft_match(item, ctx.nft.stock())
        except Exception as e:
            return {"ok": False, "error": f"Склад NFT недоступен: {e}"[:200]}
        return {"ok": True, "enabled": True, "stock": [_nft_public(g) for g in stock],
                "username": game.get_username(uid), "queue": len(game.nft_queue(1000))}

    if path == "/api/nft_wd":
        item = str(d.get("item"))
        r = nft_request(uid, item, d.get("gift"))
        r["state"] = state(uid)
        return r

    if path == "/api/nft_cancel":
        ok = game.nft_cancel(int(d.get("id", 0)), uid)
        return {"ok": ok, "state": state(uid)}

    if path == "/api/nft_my":
        return {"ok": True, "list": game.nft_list(uid, 20)}

    if path == "/api/withdrawals":
        return {"ok": True, "list": game.wd_list(uid, 30)}

    if path == "/api/topup":
        stars = int(d.get("stars", 0))
        if stars not in game.TOPUP_PACKS:
            return {"ok": False, "error": "Неверная сумма"}
        if not ctx.send_invoice:
            return {"ok": False, "error": "Оплата недоступна"}
        try:
            ctx.send_invoice(uid, stars)
        except Exception as e:
            traceback.print_exc()
            return {"ok": False, "error": f"Не удалось выставить счёт: {e}. "
                                          "Сначала нажми /start у бота в чате."}
        return {"ok": True}

    if path == "/api/contests":
        cur, last = game.contests(uid)
        return {"ok": True, "list": cur, "winners": last, "now": time.time()}

    if path == "/api/contest_join":
        return {"ok": game.contest_join(uid, int(d.get("id", 0)))}

    if path == "/api/top":
        best, _ = game.top(20)
        return {"ok": True, "place": game.place(uid),
                "list": [{"score": s, "id": i, "name": n or "Игрок"} for s, i, n in best]}

    if path == "/api/admin":
        if not is_admin(uid):
            return {"ok": False, "error": "Нет доступа"}
        return admin_api(uid, d)

    return {"ok": False, "error": "unknown"}


# ---------------- HTTP ----------------
_TEXT = ("text/", "application/javascript", "application/json", "image/svg")
_FC = {}      # путь -> (mtime_ns, raw, gz, etag): текстовые файлы сжимаются один раз и лежат в памяти


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60          # висящие соединения через туннель не копятся

    def log_message(self, *a):
        pass

    def _accepts_gzip(self):
        return "gzip" in (self.headers.get("Accept-Encoding") or "")

    def _send(self, code, body, ctype="application/json; charset=utf-8", cache="no-store", gz=None, etag=None):
        """gz: уже сжатое тело (для файлов из кэша). Для JSON сжимаем на лету, если оно больше 1.2 КБ."""
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        enc = None
        if self._accepts_gzip():
            if gz is not None:
                body, enc = gz, "gzip"
            elif len(body) > 1200 and ctype.startswith(("application/json", "text/")):
                body, enc = gzip.compress(body, 4), "gzip"
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("Vary", "Accept-Encoding")
            if enc:
                self.send_header("Content-Encoding", enc)
            if etag:
                self.send_header("ETag", etag)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
            self.close_connection = True      # клиент закрыл приложение или туннель оборвался: это не ошибка сервера

    def _file(self, root, rel, cache):
        full = os.path.normpath(os.path.join(root, rel))
        if not full.startswith(root + os.sep) or not os.path.isfile(full):
            return self._send(404, "not found", "text/plain")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        text = ctype.startswith(_TEXT)
        if text and not ctype.startswith("image/"):
            ctype += "; charset=utf-8"
        st = os.stat(full)
        etag = '"%x-%x"' % (st.st_mtime_ns, st.st_size)
        if self.headers.get("If-None-Match") == etag:
            try:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", cache)
                self.send_header("Content-Length", "0")
                self.end_headers()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
                self.close_connection = True
            return
        if text:
            ent = _FC.get(full)
            if not ent or ent[0] != st.st_mtime_ns:
                with open(full, "rb") as f:
                    raw = f.read()
                ent = (st.st_mtime_ns, raw, gzip.compress(raw, 6) if len(raw) > 600 else None)
                _FC[full] = ent
            return self._send(200, ent[1], ctype, cache, gz=ent[2], etag=etag)
        with open(full, "rb") as f:
            self._send(200, f.read(), ctype, cache, etag=etag)

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path in ("/", "/index.html"):
            return self._file(WEB, "index.html", "no-cache")
        if path.startswith("/assets/"):
            return self._file(ASSETS, path[len("/assets/"):], "public, max-age=604800")
        if path.startswith("/static/"):
            return self._file(WEB, path[len("/static/"):], "no-cache")
        if path == "/ping":
            return self._send(200, "ok", "text/plain")
        self._send(404, "not found", "text/plain")

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-U, X-S, X-N")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            uid = int(self.headers.get("X-U", "0"))
        except ValueError:
            uid = 0
        sig = self.headers.get("X-S", "")
        if not uid or not hmac.compare_digest(sig, sign(uid)):
            return self._send(401, {"ok": False, "error": "Открой игру через кнопку «Играть» в боте"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            d = json.loads(self.rfile.read(n) or b"{}") if n else {}
            name = unquote(self.headers.get("X-N", "")) or "Игрок"
            game.user(uid, name[:40])
            res = api(uid, name[:40], path, d if isinstance(d, dict) else {})
            self._send(200, res)
        except Exception as e:
            traceback.print_exc()
            self._send(500, {"ok": False, "error": f"Ошибка сервера: {e}"})


def ensure_vendor():
    """Скачивает lottie-web один раз и отдаёт со своего сервера: так анимации не зависят от CDN/VPN у игрока.
    Если не вышло (нет доступа к CDN), пробует снова раз в минуту: без lottie-web анимации рисует запасной, менее точный плеер."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "vendor", "lottie.min.js")
    import urllib.request
    os.makedirs(os.path.dirname(path), exist_ok=True)
    for attempt in range(30):
        if os.path.isfile(path) and os.path.getsize(path) > 100000:
            return
        for url in ("https://cdnjs.cloudflare.com/ajax/libs/bodymovin/5.12.2/lottie.min.js",
                    "https://cdn.jsdelivr.net/npm/lottie-web@5.12.2/build/player/lottie.min.js",
                    "https://unpkg.com/lottie-web@5.12.2/build/player/lottie.min.js"):
            try:
                data = urllib.request.urlopen(url, timeout=25).read()
                if len(data) > 100000:
                    open(path, "wb").write(data)
                    print(" lottie-web загружен локально")
                    return
            except Exception as e:
                if attempt == 0:
                    print(" lottie-web не скачался с", url.split("/")[2], e)
        time.sleep(60)


class _Srv(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def handle_error(self, request, client_address):
        import sys
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return        # обрыв связи у клиента (Broken pipe и т.п.): не засоряем консоль
        super().handle_error(request, client_address)


def start(port):
    threading.Thread(target=ensure_vendor, daemon=True).start()
    srv = _Srv(("0.0.0.0", port), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
