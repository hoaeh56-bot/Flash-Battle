"""Аккаунт «Gift Battle» (обычный пользователь Flashgram, MTProto через Telethon).
На нём лежат NFT-подарки. Отсюда бот смотрит, что есть в наличии (модель, фон, символ), и переводит выбранный
подарок игроку (payments.transferStarGift). Нужны api_id / api_hash приложения Flashgram и один раз вход по коду:
    python tools/gb_login.py
Всё хранится в .env (GB_API_ID, GB_API_HASH, ...) и в файле сессии gb.session. Никуда не отправляется, кроме сервера Flashgram."""
import asyncio
import gzip
import json
import os
import socket
import threading
import time
import traceback

BASE = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR = os.path.join(BASE, "assets", "lottie", "nftm")      # анимации моделей NFT (из .tgs в Lottie json)

# публичный ключ сервера Flashgram (DC 2), его можно показывать, это не секрет
DEFAULT_PUBKEY = """-----BEGIN RSA PUBLIC KEY-----
MIIBCgKCAQEAvXoliv9doaaoZZTh2xz5eNRaI24REVge4vpfc7XSbm33no1Iz8w5
Uyu8BoLYkz25oBWzfPgSFciybGYzcDFNJM0wTjq6Rj3ELtr+TZ/kizy3UWbxzbNv
ajfyyhLC48QcSLhSEA3Jp4vNpsh3oRjhhnEyPlCOM/WZkZ4LeZhdm+OUHzPtViYj
hIlj7wSlU/85KwRHWD9pRDHTfa3RqNkJvCCJn9olUcISjPWy5CTglapXjdkpqwWz
xcDOUF+lSWF9jIBks/zqy4UOfgct/9jBlInIO9kB3sfO2yjpl2x1ZxKnYZrsDNc0
TL70pdpTLJl2X0VRIY5hAshmjoUxcum5dQIDAQAB
-----END RSA PUBLIC KEY-----"""


def _hex(c):
    try:
        return "#%06x" % (int(c) & 0xFFFFFF)
    except (TypeError, ValueError):
        return ""


def _attr_rarity(a):
    for k in ("rarity_permille", "rarity"):
        v = getattr(a, k, None)
        if isinstance(v, int):
            return v
    return 0


class Account:
    def __init__(self, cfg):
        self.api_id = int(cfg.get("GB_API_ID") or 0)
        self.api_hash = cfg.get("GB_API_HASH") or ""
        self.host = cfg.get("GB_HOST") or "flashgram.duckdns.org"
        self.port = int(cfg.get("GB_PORT") or 2398)
        self.dc = int(cfg.get("GB_DC") or 2)
        self.session = cfg.get("GB_SESSION") or os.path.join(os.environ.get("DATA_DIR") or BASE, "gb")
        self.pubkey = cfg.get("GB_PUBKEY") or DEFAULT_PUBKEY
        self.client = None
        self.loop = None
        self.error = ""
        self.me = None
        self._stock = []
        self._stock_ts = 0.0
        self._stock_err = ""
        self._lock = threading.RLock()
        self._ready = threading.Event()

    # ---------- настройка клиента ----------
    def configured(self):
        return bool(self.api_id and self.api_hash)

    def _make_client(self):
        from telethon import TelegramClient
        from telethon.crypto import rsa
        for old in (True, False):                       # ключ сервера: «старый» SHA1-отпечаток и новый
            try:
                rsa.add_key(self.pubkey, old=old)
            except TypeError:
                rsa.add_key(self.pubkey)
                break
            except Exception:
                pass
        client = TelegramClient(self.session, self.api_id, self.api_hash)
        try:
            ip = socket.gethostbyname(self.host)
        except OSError:
            ip = self.host
        client.session.set_dc(self.dc, ip, self.port)
        return client

    # ---------- поток с asyncio ----------
    def start(self):
        """Запускает фоновый поток и подключается. Возвращает True, если аккаунт готов (вход выполнен)."""
        if not self.configured():
            self.error = "не заданы GB_API_ID и GB_API_HASH в .env"
            return False
        try:
            import telethon  # noqa: F401
        except ImportError:
            self.error = "не установлен telethon (pip install telethon)"
            return False
        threading.Thread(target=self._thread, daemon=True).start()
        self._ready.wait(40)
        return self.authorized

    authorized = False

    def _thread(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            self.client = self._make_client()
            self.loop.run_until_complete(self._connect())
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
            traceback.print_exc()
        finally:
            self._ready.set()
        self.loop.run_forever()

    async def _connect(self):
        await self.client.connect()
        self.authorized = await self.client.is_user_authorized()
        if not self.authorized:
            self.error = "вход не выполнен: запусти  python tools/gb_login.py  и введи код"
            return
        self.me = await self.client.get_me()
        self.error = ""

    def run(self, coro, timeout=90):
        if not self.loop or not self.client:
            raise RuntimeError(self.error or "аккаунт Gift Battle не запущен")
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    def status(self):
        me = self.me
        return {"configured": self.configured(), "connected": bool(self.client and self.client.is_connected()),
                "authorized": self.authorized, "error": self.error or self._stock_err,
                "me": (f"@{me.username}" if getattr(me, "username", None) else getattr(me, "first_name", "")) if me else "",
                "server": f"{self.host}:{self.port} (DC {self.dc})", "stock_total": len(self._stock),
                "stock_age": int(time.time() - self._stock_ts) if self._stock_ts else None}

    # ---------- склад ----------
    async def _scan(self):
        from telethon import functions, types
        out, offset, docs = [], "", {}
        for _ in range(20):
            res = await self.client(functions.payments.GetSavedStarGiftsRequest(
                peer=types.InputPeerSelf(), offset=offset, limit=100))
            for sg in res.gifts:
                g = sg.gift
                if type(g).__name__ != "StarGiftUnique":
                    continue
                model = backdrop = symbol = None
                for a in getattr(g, "attributes", []) or []:
                    n = type(a).__name__
                    if n == "StarGiftAttributeModel":
                        model = a
                    elif n == "StarGiftAttributeBackdrop":
                        backdrop = a
                    elif n == "StarGiftAttributePattern":
                        symbol = a
                doc = getattr(model, "document", None) if model else None
                doc_id = str(getattr(doc, "id", "") or "")
                if doc_id:
                    docs[doc_id] = doc
                msg_id = getattr(sg, "msg_id", None)
                saved_id = getattr(sg, "saved_id", None)
                can_at = getattr(sg, "can_transfer_at", None)
                out.append({
                    "id": str(msg_id if msg_id is not None else saved_id),
                    "msg_id": msg_id, "saved_id": saved_id,
                    "title": getattr(g, "title", "") or "", "slug": getattr(g, "slug", "") or "",
                    "gift_id": getattr(g, "gift_id", None) or getattr(g, "id", None) or "",
                    "num": getattr(g, "num", 0),
                    "doc": doc_id,
                    "model": getattr(model, "name", "") if model else "", "model_rare": _attr_rarity(model) if model else 0,
                    "backdrop": getattr(backdrop, "name", "") if backdrop else "",
                    "colors": [_hex(getattr(backdrop, k, 0)) for k in ("center_color", "edge_color", "pattern_color", "text_color")] if backdrop else [],
                    "symbol": getattr(symbol, "name", "") if symbol else "",
                    "total": getattr(g, "availability_total", 0), "issued": getattr(g, "availability_issued", 0),
                    "transfer_stars": getattr(sg, "transfer_stars", 0) or 0,
                    "can_at": int(can_at.timestamp()) if hasattr(can_at, "timestamp") else (int(can_at) if can_at else 0),
                })
            offset = getattr(res, "next_offset", "") or ""
            if not offset or not res.gifts:
                break
        await self._fetch_models(out, docs)
        return out

    async def _fetch_models(self, items, docs):
        """Скачивает настоящие анимации моделей (стикер .tgs) один раз и кладёт json на диск: в приложении у каждого NFT своя модель."""
        os.makedirs(MODEL_DIR, exist_ok=True)
        sem = asyncio.Semaphore(4)

        async def one(did, doc):
            path = os.path.join(MODEL_DIR, f"{did}.json")
            if os.path.isfile(path) and os.path.getsize(path) > 50:
                return
            async with sem:
                try:
                    raw = await asyncio.wait_for(self.client.download_media(doc, file=bytes), 25)
                    if raw[:2] == b"\x1f\x8b":
                        raw = gzip.decompress(raw)
                    data = json.loads(raw.decode("utf-8"))
                    if isinstance(data, dict) and "layers" in data:
                        with open(path, "w", encoding="utf-8") as f:
                            json.dump(data, f, separators=(",", ":"))
                except Exception as e:
                    print(f"[NFT] модель {did}: не скачалась ({type(e).__name__}: {e})")
        await asyncio.gather(*(one(d, doc) for d, doc in docs.items()))
        for g in items:
            g["anim"] = f"/assets/lottie/nftm/{g['doc']}.json" if g.get("doc") and os.path.isfile(os.path.join(MODEL_DIR, f"{g['doc']}.json")) else ""

    def stock(self, force=False, max_age=45):
        """Уникальные подарки на аккаунте: [{id,title,num,model,backdrop,symbol,colors,...}]. Кэш на max_age секунд."""
        with self._lock:
            if not force and self._stock_ts and time.time() - self._stock_ts < max_age:
                return list(self._stock)
        if not self.authorized:
            raise RuntimeError(self.error or "аккаунт Gift Battle не авторизован")
        try:
            data = self.run(self._scan(), 120)
            with self._lock:
                self._stock, self._stock_ts, self._stock_err = data, time.time(), ""
        except Exception as e:
            self._stock_err = f"{type(e).__name__}: {e}"
            raise
        return list(self._stock)

    def drop_from_cache(self, gid):
        with self._lock:
            self._stock = [g for g in self._stock if g["id"] != gid]

    # ---------- перевод ----------
    async def _peer(self, uid, username):
        last = None
        try:
            return await self.client.get_input_entity(int(uid))
        except Exception as e:
            last = e
        if username:
            try:
                return await self.client.get_input_entity(username.lstrip("@"))
            except Exception as e:
                last = e
        raise LookupError("не нашёл игрока в Flashgram (нужен @username или пусть напишет аккаунту Gift Battle): "
                          f"{type(last).__name__}")

    async def _transfer(self, gift, uid, username):
        from telethon import functions, types
        peer = await self._peer(uid, username)
        if gift.get("msg_id") is not None:
            inp = types.InputSavedStarGiftUser(msg_id=int(gift["msg_id"]))
        else:
            inp = types.InputSavedStarGiftChat(peer=types.InputPeerSelf(), saved_id=int(gift["saved_id"]))
        if gift.get("transfer_stars"):                 # перевод платный: оплачиваем звёздами аккаунта
            invoice = types.InputInvoiceStarGiftTransfer(stargift=inp, to_id=peer)
            form = await self.client(functions.payments.GetPaymentFormRequest(invoice=invoice))
            await self.client(functions.payments.SendStarsFormRequest(form_id=form.form_id, invoice=invoice))
        else:
            await self.client(functions.payments.TransferStarGiftRequest(stargift=inp, to_id=peer))

    def transfer(self, gift, uid, username=""):
        """Переводит подарок игроку. При ошибке бросает исключение (LookupError: игрок не найден)."""
        if not self.authorized:
            raise RuntimeError(self.error or "аккаунт Gift Battle не авторизован")
        self.run(self._transfer(gift, uid, username), 120)
        self.drop_from_cache(gift["id"])

    # ---------- вход (tools/gb_login.py) ----------
    def login_interactive(self):
        from telethon import TelegramClient  # noqa: F401
        client = self._make_client()
        phone = input("Номер аккаунта Gift Battle (с + и кодом страны): ").strip()
        client.start(phone=phone)
        me = client.loop.run_until_complete(client.get_me())
        print(f"Вход выполнен: {getattr(me, 'first_name', '')} @{getattr(me, 'username', '')} (id {me.id})")
        client.disconnect()
