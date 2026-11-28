"""Flash Battle: бот + mini app. Приветствие, кнопка «Играть», пополнение Flashgram Stars."""
import html
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback

import game
import gifts
import server

BASE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(BASE, "assets")
ENV = os.path.join(BASE, ".env")
DEFAULT_API = "https://31.76.29.36:8081"


def esc(s):
    return html.escape(str(s))


def log_api_error(where, e):
    """Печатает, какой именно вызов API упал и что ответил сервер."""
    print(f"Ошибка в {where}: {type(e).__name__}: {e}")
    fn = getattr(e, "function_name", None)
    if fn:
        print(f"   метод API: {fn}")
    res = getattr(e, "result_json", None)
    if res:
        print(f"   ответ сервера: {res}")
    traceback.print_exc()


# ---------------- конфиг ----------------
def load_env():
    cfg = {}
    if os.path.exists(ENV):
        with open(ENV, encoding="utf-8") as f:
            for line in f:
                k, _, v = line.strip().partition("=")
                if k and v:
                    cfg[k] = v
    for k in ("API_URL", "VERIFY_SSL", "BOT_TOKEN", "ADMIN_ID", "WEBAPP_URL", "WEB_PORT", "ADMIN_PANEL", "TUNNEL",
              "GB_API_ID", "GB_API_HASH", "GB_SESSION", "GB_HOST", "GB_PORT", "GB_DC", "GB_PHONE"):
        if os.environ.get(k):
            cfg[k] = os.environ[k]
    return cfg


def save_env(cfg):
    with open(ENV, "w", encoding="utf-8") as f:
        for k, v in cfg.items():
            if v != "":
                f.write(f"{k}={v}\n")


def ensure_config():
    cfg = load_env()
    changed = False
    if not cfg.get("BOT_TOKEN"):
        if not sys.stdin.isatty():
            print("Нет BOT_TOKEN. Впиши его в файл .env: BOT_TOKEN=...")
            sys.exit(1)
        cfg["BOT_TOKEN"] = input("Вставь токен бота: ").strip()
        changed = True
    for k, v in (("API_URL", DEFAULT_API), ("VERIFY_SSL", "0")):
        if k not in cfg:
            cfg[k] = v
            changed = True
    if changed:
        save_env(cfg)
    return cfg


def configure_api(cfg):
    """Подключаем свой Bot API-сервер (Flashgram) вместо api.telegram.org."""
    base = cfg.get("API_URL", "").rstrip("/")
    if not base or base.lower() in ("tg", "telegram", "default"):
        return
    from telebot import apihelper
    apihelper.API_URL = base + "/bot{0}/{1}"
    apihelper.FILE_URL = base + "/file/bot{0}/{1}"
    if cfg.get("VERIFY_SSL", "0") == "0":
        import requests
        try:
            import urllib3
            urllib3.disable_warnings()
        except Exception:
            pass
        orig = requests.Session.request

        def patched(self, method, url, **kw):
            if str(url).startswith(base):
                kw["verify"] = False
            return orig(self, method, url, **kw)
        requests.Session.request = patched


# ---------------- публичный адрес mini app (туннель) ----------------
TUNNEL_LOG = os.path.join(BASE, "tunnel.log")


def _run_tunnel(cmd, url_pattern, ready_pattern=None, wait=45, fail_pattern=None, fail_count=2):
    """Запускает туннель и ждёт, пока он реально подключится (а не просто напечатает адрес)."""
    try:
        env = dict(os.environ, SSH_ASKPASS=os.path.join(BASE, "askpass.sh"),
                   SSH_ASKPASS_REQUIRE="force", DISPLAY=os.environ.get("DISPLAY", ":0"))
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.PIPE, text=True, env=env)  # PIPE и не закрываем: при EOF на stdin ssh-сессия, а с ней туннель, закрывается
    except Exception as e:
        print(f"   не удалось запустить {cmd[0]}: {e}")
        return None, None
    found, tail = {}, []
    ready = threading.Event()
    failed = {"n": 0}
    if not ready_pattern:
        found["ready"] = True

    def reader():
        with open(TUNNEL_LOG, "a", encoding="utf-8") as log:
            log.write(f"\n=== {' '.join(cmd)} ===\n")
            for line in proc.stdout:
                log.write(line)
                log.flush()
                tail.append(line.rstrip())
                del tail[:-12]
                m = re.search(url_pattern, line)
                if m and "url" not in found:
                    found["url"] = m.group(0)
                if ready_pattern and re.search(ready_pattern, line):
                    found["ready"] = True
                if fail_pattern and re.search(fail_pattern, line):
                    failed["n"] += 1
                    if failed["n"] >= fail_count:
                        ready.set()  # дальше ждать нет смысла
                if "url" in found and found.get("ready"):
                    ready.set()
    threading.Thread(target=reader, daemon=True).start()
    ready.wait(wait)
    if ready.is_set() and "url" in found and found.get("ready"):
        return found["url"], proc
    print("   туннель не подключился. Последние строки:")
    for line in tail[-12:]:
        print("   |", line[:160])
    proc.kill()
    return None, None


def _reachable(url, tries=8):
    """Проверяем, что адрес реально отвечает снаружи (иначе Cloudflare покажет ошибку 1033)."""
    try:
        import requests
    except Exception:
        return True
    for _ in range(tries):
        try:
            r = requests.get(url.rstrip("/") + "/ping", timeout=8)
            if r.status_code == 200 and r.text.strip() == "ok":
                return True
        except Exception:
            pass
        time.sleep(2)
    return False


_TUN = {"proc": None}


def open_tunnel(port):
    ssh = ["ssh", "-o", "StrictHostKeyChecking=no", "-o", "ServerAliveInterval=30",
           "-o", "ExitOnForwardFailure=yes"]
    attempts = []
    if shutil.which("cloudflared") and os.environ.get("TUNNEL_MODE", "") != "ssh":
        # перебираем протоколы: у одних операторов режут TCP/TLS (EOF), у других UDP/QUIC
        for proto, ipv in (("http2", "4"), ("quic", "4"), ("http2", "auto"), ("quic", "auto"), ("auto", "auto")):
            attempts.append(("cloudflared/" + proto + "/ip" + ipv,
                             ["cloudflared", "tunnel", "--no-autoupdate", "--protocol", proto,
                              "--edge-ip-version", ipv, "--url", f"http://127.0.0.1:{port}"],
                             r"https://[a-z0-9-]+\.trycloudflare\.com", r"Registered tunnel connection",
                             r"TLS handshake with edge error|Unable to establish connection|failed to dial|no recent network activity"))
    elif os.environ.get("TUNNEL_MODE", "") != "ssh":
        print("cloudflared не установлен: pkg install -y cloudflared")
    if os.environ.get("TUNNEL_ONLY_CF", "0") == "1":
        ssh = None
    if ssh and shutil.which("ssh"):
        attempts.append(("localhost.run", ssh + ["-R", f"80:127.0.0.1:{port}", "nokey@localhost.run"],
                         r"https://(?!admin\.)[a-zA-Z0-9-]+\.lhr\.life", None, None))
        attempts.append(("pinggy.io", ssh + ["-p", "443", f"-R0:127.0.0.1:{port}", "-T", "free.pinggy.io"],
                         r"https://[a-zA-Z0-9.-]*pinggy[a-zA-Z0-9.-]*", None, None))
        attempts.append(("serveo.net", ssh + ["-R", f"80:127.0.0.1:{port}", "serveo.net"],
                         r"https://[a-z0-9-]+\.serveo(?:usercontent)?\.(?:net|com)", None, None))
    if os.environ.get("TUNNEL_MODE", "") == "ssh":
        if not shutil.which("ssh"):
            print("нет ssh: pkg install -y openssh")
        attempts.sort(key=lambda a: 0 if a[0] == "serveo.net" else 1)  # serveo работает лучше всех
        attempts = attempts * 2  # два круга по всем сервисам
    for name, cmd, url_re, ready_re, fail_re in attempts:
        print(f"Поднимаю туннель ({name})…")
        url, proc = _run_tunnel(cmd, url_re, ready_re, fail_pattern=fail_re)
        if not url:
            continue
        if os.environ.get("TUNNEL_MODE", "") == "ssh" or _reachable(url):
            _TUN["proc"] = proc
            time.sleep(3)
            if proc.poll() is not None:
                print("   туннель закрылся сразу после запуска, пробую другой способ")
                continue
            _TUN["proc"] = proc
            return url  # в ssh-режиме верим туннелю: проверка /ping через VPN даёт ложный отказ
        print(f"   адрес {url} не отвечает, пробую другой способ")
        proc.kill()
    return None


# ---------------- бот ----------------
class App:
    def __init__(self, bot, types, username, admin_id):
        self.bot, self.types, self.username, self.admin_id = bot, types, username, admin_id

    def play_button(self, uid, name):
        """Кнопка mini app с персональной подписанной ссылкой."""
        return self.types.WebAppInfo(url=server.webapp_link(uid, name))

    def reply_play(self, uid, name):
        t = self.types
        kb = t.ReplyKeyboardMarkup(resize_keyboard=True, is_persistent=True)
        kb.add(t.KeyboardButton("Играть", web_app=self.play_button(uid, name)))
        return kb

    def welcome(self, chat_id, uid, name):
        t = self.types
        u = game.user(uid, name)
        text = (f"<b>Добро пожаловать во Flash Battle!</b>\n\n"
                f"Открывай кейсы, собирай редкие предметы, делай апгрейды и крафты, "
                f"участвуй в конкурсах и поднимайся в топе.\n\n"
                f"Баланс: <b>{game.fmt(u['balance'])}</b> звёзд\n\n"
                f"Нажми <b>«Играть»</b> внизу, чтобы открыть игру.")
        base = server.ctx.webapp_url
        if base.startswith("https://"):
            reply = t.ReplyKeyboardMarkup(resize_keyboard=True, is_persistent=True)
            reply.add(t.KeyboardButton("Играть", web_app=self.play_button(uid, name)))
            inline = t.InlineKeyboardMarkup()
            inline.row(t.InlineKeyboardButton("Играть", web_app=self.play_button(uid, name)))
            inline.row(t.InlineKeyboardButton("Пополнить", callback_data="buy"))
        else:
            reply = None
            inline = t.InlineKeyboardMarkup()
            inline.row(t.InlineKeyboardButton("Пополнить", callback_data="buy"))
            text += "\n\nАдрес mini app ещё не настроен (WEBAPP_URL в .env)."
        # Flashgram отвечает CHAT_ID_INVALID на sendPhoto, поэтому приветствие идёт обычным текстом
        self.bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=reply)
        try:
            self.bot.send_message(chat_id, "Быстрые действия:", reply_markup=inline)
        except Exception as e:
            log_api_error(f"send_message inline chat={chat_id}", e)

    def packs_markup(self):
        t = self.types
        m = t.InlineKeyboardMarkup(row_width=3)
        m.add(*[t.InlineKeyboardButton(f"{n} звёзд", callback_data=f"buy:{n}") for n in game.TOPUP_PACKS])
        return m

    def send_invoice(self, uid, stars):
        """Выставляет счёт в Flashgram Stars (валюта XTR, провайдер не нужен)."""
        t = self.types
        self.bot.send_invoice(
            uid, title=f"Пополнение: {stars} Flashgram Stars",
            description=f"{stars} Flashgram Stars для игры во Flash Battle. Зачисляются на баланс сразу после оплаты.",
            invoice_payload=f"topup:{stars}", provider_token="", currency="XTR",
            prices=[t.LabeledPrice(label=f"{stars} Flashgram Stars", amount=stars)])

    def register(self):
        bot, t = self.bot, self.types

        def safe(fn):
            def wrapper(m):
                try:
                    fn(m)
                except Exception as e:
                    log_api_error(f"/{fn.__name__} chat={getattr(m.chat, 'id', '?')}", e)
            wrapper.__name__ = fn.__name__
            return wrapper

        @bot.message_handler(commands=["start", "menu", "play"])
        @safe
        def start(m):
            parts = (m.text or "").split()
            ref = None
            if len(parts) > 1 and parts[1].startswith("ref_") and parts[1][4:].isdigit():
                ref = int(parts[1][4:])
            name = m.from_user.first_name or "Игрок"
            game.user(m.from_user.id, name, ref)
            self.welcome(m.chat.id, m.from_user.id, name)

        @bot.message_handler(commands=["buy"])
        @safe
        def buy(m):
            game.user(m.from_user.id, m.from_user.first_name or "")
            bot.send_message(m.chat.id, "<b>Пополнение баланса</b>\nВыбери пакет: бот пришлёт счёт, "
                             "оплати его Flashgram Stars.", parse_mode="HTML", reply_markup=self.packs_markup())

        @bot.message_handler(commands=["help"])
        @safe
        def help_(m):
            bot.send_message(m.chat.id, "<b>Flash Battle</b>\n\n/start: приветствие и кнопка «Играть»\n"
                             "/buy: пополнить баланс звёздами\n/promo КОД: промокод\n/id: твой ID", parse_mode="HTML")

        @bot.message_handler(commands=["id"])
        @safe
        def my_id(m):
            bot.send_message(m.chat.id, f"Твой ID: <code>{m.from_user.id}</code>", parse_mode="HTML")

        @bot.message_handler(commands=["promo"])
        @safe
        def promo(m):
            parts = (m.text or "").split()
            if len(parts) < 2:
                return bot.send_message(m.chat.id, "Напиши так: /promo КОД")
            game.user(m.from_user.id, m.from_user.first_name or "")
            res = game.use_promo(m.from_user.id, parts[1])
            if res is None:
                bot.send_message(m.chat.id, "Такого промокода нет")
            elif res == 0:
                bot.send_message(m.chat.id, "Ты уже использовал этот промокод")
            else:
                bot.send_message(m.chat.id, f"Промокод активирован: +{res} звёзд")

        @bot.message_handler(commands=["give"])
        @safe
        def give(m):
            if not self.admin_id or m.from_user.id != self.admin_id:
                return
            parts = (m.text or "").split()
            try:
                uid, amount = int(parts[1]), int(parts[2])
            except Exception:
                return bot.send_message(m.chat.id, "Формат: /give ID сумма")
            game.user(uid)
            game.add_balance(uid, amount)
            bot.send_message(m.chat.id, f"{uid}: {amount:+d} звёзд")

        @bot.message_handler(commands=["stats"])
        @safe
        def stats(m):
            if self.admin_id and m.from_user.id == self.admin_id:
                bot.send_message(m.chat.id, f"Игроков: {game.total_users()}")

        @bot.callback_query_handler(func=lambda c: (c.data or "").startswith("buy"))
        def cb_buy(call):
            try:
                game.user(call.from_user.id, call.from_user.first_name or "")
                if call.data == "buy":
                    bot.answer_callback_query(call.id)
                    bot.send_message(call.message.chat.id, "<b>Пополнение баланса</b>\nВыбери пакет:",
                                     parse_mode="HTML", reply_markup=self.packs_markup())
                    return
                n = int(call.data.split(":")[1])
                if n not in game.TOPUP_PACKS:
                    return bot.answer_callback_query(call.id, "Неверная сумма")
                self.send_invoice(call.from_user.id, n)
                bot.answer_callback_query(call.id, "Счёт отправлен")
            except Exception as e:
                log_api_error(f"callback {call.data}", e)
                try:
                    bot.answer_callback_query(call.id, "Не удалось выставить счёт")
                except Exception:
                    pass

        @bot.pre_checkout_query_handler(func=lambda q: True)
        def pre_checkout(q):
            try:
                ok = q.currency == "XTR" and (q.invoice_payload or "").startswith("topup:")
                bot.answer_pre_checkout_query(q.id, ok=ok, error_message=None if ok else "Неверный счёт")
            except Exception as e:
                log_api_error("pre_checkout", e)

        @bot.message_handler(content_types=["successful_payment"])
        @safe
        def paid(m):
            sp = m.successful_payment
            uid = m.from_user.id
            try:
                n = int((sp.invoice_payload or "").split(":")[1])
            except Exception:
                n = 0
            if sp.currency != "XTR" or n <= 0 or sp.total_amount != n:
                print(f"Странный платёж от {uid}: {sp.currency} {sp.total_amount} {sp.invoice_payload}")
                return
            charge = sp.telegram_payment_charge_id or f"{uid}-{time.time()}"
            bal = game.credit_stars(uid, n, charge)
            if bal is None:
                return  # этот платёж уже был зачислен
            print(f"Оплата: user {uid} +{n} звёзд (charge {charge})")
            kb = None
            if server.ctx.webapp_url.startswith("https://"):
                kb = t.InlineKeyboardMarkup()
                kb.row(t.InlineKeyboardButton("Играть", web_app=self.play_button(uid, m.from_user.first_name)))
            bot.send_message(m.chat.id, f"Оплата прошла! Зачислено <b>+{n}</b> звёзд\n"
                             f"Баланс: <b>{game.fmt(bal)}</b> ", parse_mode="HTML", reply_markup=kb)


def main():
    cfg = ensure_config()
    try:
        import telebot
        from telebot import types
    except ImportError:
        print("Не установлена библиотека. Выполни: pip install -r requirements.txt")
        sys.exit(1)
    configure_api(cfg)
    game.init()
    bot = telebot.TeleBot(cfg["BOT_TOKEN"], threaded=True)
    try:
        me = bot.get_me()
    except Exception as e:
        print(f"Не удалось подключиться: {e}")
        print(f"   Адрес API: {cfg.get('API_URL')}")
        print("   Проверь токен и адрес в файле .env (nano .env) и запусти снова.")
        sys.exit(1)
    admin = int(cfg["ADMIN_ID"]) if str(cfg.get("ADMIN_ID", "")).isdigit() else 0
    app = App(bot, types, me.username, admin)

    # веб-часть: mini app + API
    port = int(cfg.get("WEB_PORT") or os.environ.get("PORT") or 8080)
    ctx = server.ctx
    ctx.token, ctx.bot_username, ctx.admin_id = cfg["BOT_TOKEN"], me.username, admin
    ctx.admin_mode = "all" if cfg.get("ADMIN_PANEL", "owner").lower() == "all" else "owner"
    ctx.send_invoice = app.send_invoice
    ctx.notify_admin = (lambda text: bot.send_message(admin, text)) if admin else None
    ctx.notify_user = lambda u, text: bot.send_message(u, text)
    ctx.fetch_gifts = lambda: gifts.fetch_available(cfg["BOT_TOKEN"])
    ctx.bot_balance = lambda: gifts.bot_stars(cfg["BOT_TOKEN"])
    ctx.withdraw_stars = lambda n: gifts.withdraw_stars(cfg["BOT_TOKEN"], n)      # withdrawStarBalance(star_count)

    game.nft_reset_stuck()
    if cfg.get("GB_API_ID") and cfg.get("GB_API_HASH"):
        import nftacc
        acc = nftacc.Account(cfg)
        ctx.nft = acc

        def start_nft():
            ok = acc.start()
            print(f" Аккаунт Gift Battle: {'готов ' + acc.status()['me'] if ok else 'не готов: ' + acc.error}")
            if ok:
                server.nft_worker()
        threading.Thread(target=start_nft, daemon=True).start()
    else:
        print(" Вывод NFT выключен (нет GB_API_ID / GB_API_HASH в .env)")

    def sync_gifts():
        """Забирает каталог подарков Flashgram (со стикерами) и пересобирает кейс. Раз в 6 часов."""
        while True:
            try:
                n = server._gifts_sync()
                print(f" Подарки Flashgram загружены: {n}")
            except Exception as e:
                print(f" Подарки Flashgram не загрузились: {e}")
            time.sleep(6 * 3600)
    threading.Thread(target=sync_gifts, daemon=True).start()
    if not admin:
        print("ADMIN_ID не задан: админ-панель никому не видна. Напиши боту /id и впиши свой ID в .env (ADMIN_ID=...)")
    server.start(port)
    print(f" Mini app слушает порт {port}")

    url = cfg.get("WEBAPP_URL", "").strip()
    if not url and cfg.get("TUNNEL", "auto") != "off":
        url = open_tunnel(port) or ""
    ctx.webapp_url = url
    if url:
        print(f"Адрес mini app: {url}")
    else:
        print(" Нет публичного HTTPS-адреса для mini app. Установи туннель: pkg install cloudflared")
        print("    или впиши свой адрес в .env: WEBAPP_URL=https://твой-домен")

    app.register()

    def watchdog():
        """Туннель упал: выходим, start.sh/start_vpn.sh перезапустит бота и поднимет новый туннель."""
        while True:
            time.sleep(20)
            pr = _TUN["proc"]
            if pr is not None and pr.poll() is not None:
                print("Туннель закрылся, перезапускаю бота...")
                os._exit(1)
    threading.Thread(target=watchdog, daemon=True).start()

    def refresh_buttons():
        """Адрес изменился: шлём игрокам свежую кнопку «Играть» (старые кнопки ведут на мёртвый адрес)."""
        if cfg.get("REFRESH_BUTTONS", "1") == "0" or not url.startswith("https://"):
            return
        last_file = os.path.join(BASE, ".last_url")
        try:
            last = open(last_file, encoding="utf-8").read().strip()
        except OSError:
            last = ""
        if last == url:
            return
        with open(last_file, "w", encoding="utf-8") as f:
            f.write(url)
        if not last:
            return
        ids = game.all_user_ids()[-300:]
        print(f"Адрес сменился, отправляю свежую кнопку {len(ids)} игрокам...")
        for uid in ids:
            try:
                u = game.user(uid)
                bot.send_message(uid, "Игра обновилась. Нажми «Играть» внизу, чтобы открыть её снова.",
                                 reply_markup=app.reply_play(uid, u["name"]))
            except Exception:
                pass
            time.sleep(0.1)
    threading.Thread(target=refresh_buttons, daemon=True).start()
    try:
        bot.set_my_commands([types.BotCommand("start", "Начать / кнопка «Играть»"),
                             types.BotCommand("buy", "Пополнить баланс звёздами"),
                             types.BotCommand("promo", "Ввести промокод"),
                             types.BotCommand("help", "Помощь")])
    except Exception:
        pass

    def listener(updates):
        for u in updates:
            try:
                fu = getattr(u, "from_user", None) or getattr(getattr(u, "message", None), "from_user", None)
                if fu is not None and getattr(fu, "username", None):
                    game.set_username(fu.id, fu.username)
            except Exception:
                pass
            try:
                m = u.message or u.callback_query
                chat = getattr(m, "chat", None) or getattr(getattr(m, "message", None), "chat", None)
                print(f"← {getattr(m, 'text', None) or getattr(m, 'data', None)!r} "
                      f"chat={getattr(chat, 'id', '?')} type={getattr(chat, 'type', '?')}")
            except Exception:
                pass
    bot.set_update_listener(listener)

    print("\n  ╔═══════════════════════════════╗\n  ║  ⚡ FLASH BATTLE  v%-9s    ║\n  ╚═══════════════════════════════╝" % game.VERSION)
    print(f"Flash Battle v{game.VERSION} запущен: @{me.username}  папка: {BASE}  (остановить: Ctrl+C)")
    bot.infinity_polling(timeout=30, long_polling_timeout=30,
                         allowed_updates=["message", "callback_query", "pre_checkout_query"])


if __name__ == "__main__":
    main()
