"""Flash Battle: игровая логика. Баланс в ⭐ (игровых звёздах), пополняется через Flashgram Stars."""
import re
import json
import os
import random
import sqlite3
import threading
import time

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR") or BASE     # на хостах с временным диском: DATA_DIR=/data
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "flash.db")

START_BALANCE = 100
WD_MIN = 1000            # минимум для вывода звёзд (метод withdrawStarBalance)
REF_BONUS = 25
DAY = 86400
BONUS_BASE = 10
BONUS_STEP = 5
CRAFT_MIN, CRAFT_MAX = 3, 10
VERSION = "4.2"
GOLD_HOLE_P = 0.15       # как часто в апгрейде появляется золотая лунка «?»
GOLD_MAX_MULT = 3.0      # секретный дроп не дороже цели ×3
UPGRADE_RTP = 0.70       # шанс = ставка / цена цели * RTP (чем меньше, тем чаще апгрейд сливает)
UPGRADE_MAX = 0.70
CASE_RTP = 0.60          # средний возврат кейса: на 100 ⭐ в среднем возвращается CASE_RTP*100 ⭐
CASE_MIN_K = 1.1         # крутизна: вес предмета = цена^-K; чем больше K, тем реже дорогие
UPGRADE_MIN = 0.02
EVENT_PERIOD = 3 * DAY   # фарм-кейсы «обновляются» раз в 3 дня (таймер в приложении)

# пакеты пополнения: ⭐ за ⭐ Flashgram Stars (1:1)
CRAFT_NEED = 5
TOPUP_PACKS = [50, 100, 250, 500, 1000, 2500]

# key, название, эмодзи, вес выпадения, множитель стоимости предмета
RARITIES = [
    ("common", "Обычный", "", 58, 0.25),
    ("rare", "Редкий", "", 27, 0.6),
    ("epic", "Эпический", "", 10, 1.6),
    ("legend", "Легендарный", "", 4, 5.0),
    ("mythic", "Мифический", "", 1, 15.0),
]
RKEYS = [r[0] for r in RARITIES]
RINFO = {r[0]: r for r in RARITIES}
LAYOUT = ["common"] * 3 + ["rare"] * 3 + ["epic"] * 2 + ["legend", "mythic"]

CATEGORIES = [
    ("cheap", "Дешёвые"),
    ("mix", "Средние"),
    ("pro", "Дорогие"),
]

PROMOS = {"FLASH50": 50, "WELCOME": 30, "TEST1000": 1000}
BADGES = {"gta6": "НОВИНКА", "nft": "NFT", "farm": "Хит", "elite": "ТОП", "legend": "ТОП", "royal": "Новое", "love": "Новое", "party": "Новое", "zoo": "Новое", "mini": "Новое"}

# Мини и Фарм: только эти подарки (по названию целиком), NFT там нет
ONLY_NAMES = {"mini": ("heart", "bear", "teddybear", "rocket", "сердце", "сердечко", "мишка", "медведь", "ракета"),
              "farm": ("heart", "bear", "teddybear", "rocket", "ring", "сердце", "сердечко", "мишка", "медведь", "ракета", "кольцо")}
ONLY_MAX = {"mini": 50}      # в Мини только подарки до 50 ⭐ (кольцо за 100 уходит в Фарм)
# id, название, категория, цена, палитра, предметы (по порядку LAYOUT: название, форма)
_CASES = []   # свои кейсы больше не используются: остались «Фарм» и «NFT» (собираются из подарков)

CASES = {}
ITEMS = {}
POOL = {k: [] for k in RKEYS}
for _cid, _name, _cat, _price, _pal, _items in _CASES:
    eff = _price if _price else 40
    seen = {k: 0 for k in RKEYS}
    ids = []
    for _i, ((_iname, _shape), _r) in enumerate(zip(_items, LAYOUT)):
        k = seen[_r]
        seen[_r] += 1
        value = max(1, round(eff * RINFO[_r][4] * (0.9 + 0.1 * (k % 3))))
        iid = f"{_cid}.{_i}"
        ITEMS[iid] = {"id": iid, "name": _iname, "shape": _shape, "rarity": _r,
                      "value": value, "case": _cid, "pal": _pal}
        POOL[_r].append(iid)
        ids.append(iid)
    CASES[_cid] = {"id": _cid, "name": _name, "cat": _cat, "price": _price,
                   "pal": _pal, "items": ids}
CASE_ORDER = [c[0] for c in _CASES]


def nft_fixed(cid, ids, price):
    """Шанс каждого NFT в кейсе в процентах: чем дороже кейс, тем чаще NFT (вклад NFT в возврат = доля от цены кейса).
    В обычных кейсах NFT дают ~5% цены кейса суммарно (не больше 5% на штуку), в кейсе «NFT-подарки» ~20% (не больше 8%)."""
    nf = [i for i in ids if i.startswith("nft.")]
    if not nf or price <= 0:
        return {}
    c, cap = (0.20, 8.0) if cid == "nft" else (0.05, 5.0)
    return {i: min(cap, c * price / (len(nf) * ITEMS[i]["value"]) * 100) for i in nf}


def value_chances(ids, price, rtp=None, fixed=None):
    """Шансы по стоимости: вес = цена^-k, дорогой предмет всегда реже дешёвого (k >= CASE_MIN_K).
    k растёт, пока средний выигрыш не упадёт до price * CASE_RTP. Проценты в приложении = реальные шансы."""
    fixed = {i: p for i, p in (fixed or {}).items() if i in ids}
    fsum = sum(fixed.values()) / 100
    if fixed:
        rest = [i for i in ids if i not in fixed]
        if not rest:
            return {i: p / fsum for i, p in fixed.items()}
        tgt = price * (CASE_RTP if rtp is None else rtp)
        tgt = (tgt - sum(ITEMS[i]["value"] * p / 100 for i, p in fixed.items())) / max(0.05, 1 - fsum)
        sub = value_chances(rest, tgt / (CASE_RTP if rtp is None else rtp), rtp)
        out = {i: p * (1 - fsum) for i, p in sub.items()}
        out.update(fixed)
        return out
    vals = [ITEMS[i]["value"] for i in ids]
    target = price * (CASE_RTP if rtp is None else rtp)

    def ev(k):
        ws = [v ** -k for v in vals]
        return sum(v * w for v, w in zip(vals, ws)) / sum(ws)
    lo, hi = float(CASE_MIN_K), max(8.0, float(CASE_MIN_K) + 4)
    if ev(lo) <= target:
        k = lo
    elif ev(hi) >= target:
        k = hi
    else:
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if ev(mid) > target else (lo, mid)
        k = (lo + hi) / 2
    ws = [v ** -k for v in vals]
    t = sum(ws)
    return {i: w / t * 100 for i, w in zip(ids, ws)}


def recompute_chances():
    """Пересчитать шансы всех кейсов (после смены CASE_RTP / CASE_MIN_K в настройках)."""
    for c in CASES.values():
        if c.get("chances") is not None and c["price"] > 0:
            c["chances"] = value_chances(c["items"], c["price"], fixed=nft_fixed(c["id"], c["items"], c["price"]))

# NFT-подарки с анимацией (Lottie): key, название, редкость, цена в звёздах
NFT_GIFTS = [
    ("wreath", "Wreath", "rare", 75),
    ("pendant", "Pendant", "epic", 500),
    ("durovcap", "Durov's Cap", "legend", 1300),
    ("pepe", "Pepe", "mythic", 5000),
]
_nft_ids = []
for _k, _n, _r, _v in NFT_GIFTS:
    ITEMS[f"nft.{_k}"] = {"id": f"nft.{_k}", "name": _n, "shape": "gift", "rarity": _r, "value": _v,
                          "case": "nft", "pal": "gold", "lottie": _k}
    POOL[_r].append(f"nft.{_k}")
    _nft_ids.append(f"nft.{_k}")
NFT_CASE_PRICE = 700
CASES["nft"] = {"id": "nft", "name": "NFT-подарки", "cat": "pro", "price": NFT_CASE_PRICE,
                "pal": "gold", "items": _nft_ids, "chances": value_chances(_nft_ids, NFT_CASE_PRICE, fixed=nft_fixed("nft", _nft_ids, NFT_CASE_PRICE))}
CASE_ORDER[:] = ["nft"]


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


def case_chances(case_id):
    """Шанс каждого предмета в кейсе, %."""
    case = CASES[case_id]
    if case.get("chances"):
        return dict(case["chances"])
    total = sum(RINFO[r][3] for r in {ITEMS[x]["rarity"] for x in case["items"]})
    out = {}
    for iid in case["items"]:
        r = ITEMS[iid]["rarity"]
        n = sum(1 for x in case["items"] if ITEMS[x]["rarity"] == r)
        out[iid] = RINFO[r][3] / total * 100 / n
    return out


def expected_value(case_id):
    ch = case_chances(case_id)
    return sum(ITEMS[i]["value"] * p / 100 for i, p in ch.items())


def roll(case_id):
    case = CASES[case_id]
    if case.get("chances"):
        return random.choices(case["items"], weights=[case["chances"][i] for i in case["items"]], k=1)[0]
    weights = [RINFO[ITEMS[i]["rarity"]][3] /
               sum(1 for x in case["items"] if ITEMS[x]["rarity"] == ITEMS[i]["rarity"])
               for i in case["items"]]
    return random.choices(case["items"], weights=weights, k=1)[0]


# ---------------- база данных ----------------
_lock = threading.RLock()
_db = None


def init(path=DB_PATH):
    global _db
    with _lock:
        _db = sqlite3.connect(path, check_same_thread=False)
        _db.row_factory = sqlite3.Row
        _db.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY, name TEXT, balance INTEGER, opened INTEGER DEFAULT 0,
            streak INTEGER DEFAULT 0, last_bonus REAL DEFAULT 0, ref_by INTEGER,
            refs INTEGER DEFAULT 0, joined REAL, best_value INTEGER DEFAULT 0,
            best_item TEXT, welcome INTEGER DEFAULT 0, free_last REAL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS inv(uid INTEGER, item TEXT, qty INTEGER,
            PRIMARY KEY(uid, item));
        CREATE TABLE IF NOT EXISTS promo_used(uid INTEGER, code TEXT, PRIMARY KEY(uid, code));
        CREATE TABLE IF NOT EXISTS payments(charge_id TEXT PRIMARY KEY, uid INTEGER,
            stars INTEGER, ts REAL);
        CREATE TABLE IF NOT EXISTS star_wd(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER, stars INTEGER,
            status TEXT DEFAULT 'pending', resp TEXT DEFAULT '', ts REAL, done_ts REAL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS contests(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT,
            prize INTEGER, ends REAL, period REAL, winner_id INTEGER, winner_name TEXT,
            done INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS gifts(gift_id TEXT PRIMARY KEY, stars INTEGER, title TEXT,
            active INTEGER DEFAULT 1, img TEXT DEFAULT '', manual INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS live_feed(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER, name TEXT, case_id TEXT, item TEXT, value INTEGER, ts REAL);
        CREATE TABLE IF NOT EXISTS contest_join(cid INTEGER, uid INTEGER, PRIMARY KEY(cid, uid));
        """)
        try:
            _db.execute("ALTER TABLE gifts ADD COLUMN img TEXT DEFAULT ''")
        except sqlite3.OperationalError:
            pass
        _db.executescript("""
        CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v REAL);
        CREATE TABLE IF NOT EXISTS promos(code TEXT PRIMARY KEY, amount INTEGER,
            max_uses INTEGER DEFAULT 0, uses INTEGER DEFAULT 0, active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS banned(uid INTEGER PRIMARY KEY, reason TEXT, ts REAL);
        CREATE TABLE IF NOT EXISTS nft_wd(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER, item TEXT, username TEXT DEFAULT '',
            want_model TEXT DEFAULT '', status TEXT DEFAULT 'queued', gift TEXT DEFAULT '', note TEXT DEFAULT '', ts REAL, done_ts REAL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS nft_alias(item TEXT, token TEXT, PRIMARY KEY(item, token));
        CREATE TABLE IF NOT EXISTS usernames(uid INTEGER PRIMARY KEY, username TEXT, ts REAL);
        CREATE TABLE IF NOT EXISTS upg_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, uid INTEGER,
            stake INTEGER, chance REAL, win INTEGER, payout INTEGER);
        """)
        for _code, _amt in PROMOS.items():
            _db.execute("INSERT OR IGNORE INTO promos(code, amount) VALUES(?,?)", (_code, _amt))
        _odds = _db.execute("SELECT v FROM settings WHERE k='_odds_v'").fetchone()
        if not _odds or _odds[0] < 3:          # в версии 4.2 шансы кейсов стали жёстче: старые сохранённые значения сбрасываем один раз
            _db.execute("DELETE FROM settings WHERE k IN ('CASE_RTP','CASE_MIN_K')")
            _db.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('_odds_v',3)")
        _load_settings()
        _db.commit()
        rebuild_gift_case()
        recompute_chances()
        _migrate_old_items()
        if _db.execute("SELECT COUNT(*) c FROM contests").fetchone()["c"] == 0:
            now = time.time()
            for title, prize, period in (("Конкурс недели", 500, 7 * DAY),
                                         ("Ежедневный розыгрыш", 100, DAY),
                                         ("Звёздный джекпот", 1500, 14 * DAY)):
                _db.execute("INSERT INTO contests(title,prize,ends,period) VALUES(?,?,?,?)",
                            (title, prize, now + period / 2, period))
        _db.commit()


# цены старых (удалённых) кейсов: нужны только чтобы вернуть звёзды за старые предметы
_LEGACY = {"daily": 0, "welcome": 0, "starter": 20, "forest": 40, "neon": 75, "lava": 150, "ocean": 250, "pixel": 400,
           "space": 750, "dragon": 1200, "cyber": 2000, "gold": 3500, "pack_std": 100, "pack_val": 260, "pack_rare": 800,
           "pack_epic": 1500, "pack_leg": 3000, "event_moon": 65, "event_turbo": 85}


def _legacy_value(iid):
    try:
        cid, idx = iid.rsplit(".", 1)
        idx = int(idx)
        eff = _LEGACY[cid] or 40
        r = LAYOUT[idx]
        k = sum(1 for x in LAYOUT[:idx] if x == r)
        return max(1, round(eff * RINFO[r][4] * (0.9 + 0.1 * (k % 3))))
    except Exception:
        return 0


def _migrate_old_items():
    for ddl in ("ALTER TABLE gifts ADD COLUMN manual INTEGER DEFAULT 0", "ALTER TABLE gifts ADD COLUMN img TEXT DEFAULT ''"):
        try:
            _db.execute(ddl)
        except sqlite3.OperationalError:
            pass
    """Предметы удалённых кейсов (аура демона и т.п.) из инвентарей продаются за звёзды, чтобы ничего не ломалось."""
    for r in _db.execute("SELECT uid, item, qty FROM inv").fetchall():
        if r["item"] in ITEMS:
            continue
        pay = _legacy_value(r["item"]) * r["qty"]
        if pay:
            _db.execute("UPDATE users SET balance=balance+? WHERE id=?", (pay, r["uid"]))
        _db.execute("DELETE FROM inv WHERE uid=? AND item=?", (r["uid"], r["item"]))
    for u in _db.execute("SELECT id, best_item FROM users WHERE best_item IS NOT NULL").fetchall():
        if u["best_item"] not in ITEMS:
            _db.execute("UPDATE users SET best_item=NULL, best_value=0 WHERE id=?", (u["id"],))
    _db.commit()


def _row(uid):
    return _db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


def user(uid, name="", ref=None):
    """Возвращает пользователя, создавая при первом заходе (+бонус за приглашение)."""
    with _lock:
        row = _row(uid)
        if row is None:
            _db.execute("INSERT INTO users(id,name,balance,joined) VALUES(?,?,?,?)",
                        (uid, name, START_BALANCE, time.time()))
            if ref and ref != uid and _row(ref) is not None:
                _db.execute("UPDATE users SET ref_by=?, balance=balance+? WHERE id=?",
                            (ref, REF_BONUS, uid))
                _db.execute("UPDATE users SET balance=balance+?, refs=refs+1 WHERE id=?",
                            (REF_BONUS, ref))
            _db.commit()
            row = _row(uid)
        elif name and row["name"] != name:
            _db.execute("UPDATE users SET name=? WHERE id=?", (name, uid))
            _db.commit()
            row = _row(uid)
        return dict(row)


def add_balance(uid, delta):
    with _lock:
        _db.execute("UPDATE users SET balance=balance+? WHERE id=?", (delta, uid))
        _db.commit()


def inv_list(uid):
    """[(item_id, qty)] по убыванию редкости и стоимости."""
    with _lock:
        rows = _db.execute("SELECT item, qty FROM inv WHERE uid=? AND qty>0", (uid,)).fetchall()
    items = [(r["item"], r["qty"]) for r in rows if r["item"] in ITEMS]
    items.sort(key=lambda x: (-RKEYS.index(ITEMS[x[0]]["rarity"]), -ITEMS[x[0]]["value"]))
    return items


def inv_qty(uid, item):
    with _lock:
        r = _db.execute("SELECT qty FROM inv WHERE uid=? AND item=?", (uid, item)).fetchone()
    return r["qty"] if r else 0


def _inv_add(uid, item, qty=1):
    _db.execute("INSERT INTO inv(uid,item,qty) VALUES(?,?,?) "
                "ON CONFLICT(uid,item) DO UPDATE SET qty=qty+?", (uid, item, qty, qty))


def _inv_take(uid, item, qty):
    _db.execute("UPDATE inv SET qty=qty-? WHERE uid=? AND item=?", (qty, uid, item))
    _db.execute("DELETE FROM inv WHERE uid=? AND qty<=0", (uid,))


def inv_value(uid):
    return sum(ITEMS[i]["value"] * q for i, q in inv_list(uid))


# ---------------- действия ----------------
def free_status(uid, case_id):
    """(можно_открыть, секунд_до_доступности, причина)"""
    u = user(uid)
    if case_id == "welcome":
        return (not u["welcome"], 0, "Приветственный кейс можно открыть только один раз")
    if case_id == "daily":
        wait = u["free_last"] + DAY - time.time()
        return (wait <= 0, max(0, int(wait)), "Ежедневный кейс ещё не готов")
    return (True, 0, "")


def open_cases(uid, case_id, n=1):
    case = CASES.get(case_id)
    if not case:
        return {"ok": False, "error": "Этого кейса больше нет", "wait": 0}
    n = max(1, min(int(n), 5))
    with _lock:
        u = user(uid)
        if case["price"] == 0:
            n = 1
            ok, wait, why = free_status(uid, case_id)
            if not ok:
                return {"ok": False, "error": why, "wait": wait}
        cost = case["price"] * n
        if u["balance"] < cost:
            return {"ok": False, "error": f"Не хватает звёзд: нужно {fmt(cost)}, "
                                          f"у тебя {fmt(u['balance'])}", "wait": 0}
        drops = [roll(case_id) for _ in range(n)]
        for d in drops:
            _inv_add(uid, d)
            _db.execute("INSERT INTO live_feed(uid,name,case_id,item,value,ts) VALUES(?,?,?,?,?,?)",
                        (uid, u["name"] or "Игрок", case_id, d, ITEMS[d]["value"], time.time()))
        best = max(drops, key=lambda i: ITEMS[i]["value"])
        sets = "balance=balance-?, opened=opened+?"
        args = [cost, n]
        if case_id == "welcome":
            sets += ", welcome=1"
        if case_id == "daily":
            sets += ", free_last=?"
            args.append(time.time())
        if ITEMS[best]["value"] > u["best_value"]:
            sets += ", best_value=?, best_item=?"
            args += [ITEMS[best]["value"], best]
        _db.execute(f"UPDATE users SET {sets} WHERE id=?", args + [uid])
        _db.commit()
        return {"ok": True, "drops": drops, "cost": cost, "balance": user(uid)["balance"]}


def sell(uid, item, qty=None):
    """Продать qty штук (None = все). Возвращает полученные монеты."""
    with _lock:
        if item not in ITEMS:
            return 0
        have = inv_qty(uid, item)
        qty = have if qty is None else min(qty, have)
        if qty <= 0:
            return 0
        gain = ITEMS[item]["value"] * qty
        _inv_take(uid, item, qty)
        _db.execute("UPDATE users SET balance=balance+? WHERE id=?", (gain, uid))
        _db.commit()
        return gain


def sell_many(uid, drops):
    """Продать список выпавших предметов (если ещё есть в инвентаре)."""
    gain = 0
    with _lock:
        for iid in drops:
            gain += sell(uid, iid, 1)
    return gain


def sell_rarity(uid, rarity):
    gain = 0
    with _lock:
        for iid, q in inv_list(uid):
            if ITEMS[iid]["rarity"] == rarity:
                gain += sell(uid, iid, q)
    return gain


def sell_dupes(uid):
    """Продать повторки: оставить по одному предмету каждого вида."""
    gain = 0
    with _lock:
        for iid, q in inv_list(uid):
            if q > 1:
                gain += sell(uid, iid, q - 1)
    return gain


def rarity_count(uid, rarity):
    return sum(q for i, q in inv_list(uid) if ITEMS[i]["rarity"] == rarity)


def craft(uid, rarity):
    """5 самых дешёвых предметов редкости -> 1 случайный предмет следующей редкости."""
    if rarity not in RKEYS[:-1]:
        return None
    with _lock:
        mine = [(i, q) for i, q in inv_list(uid) if ITEMS[i]["rarity"] == rarity]
        if sum(q for _, q in mine) < CRAFT_NEED:
            return None
        mine.sort(key=lambda x: ITEMS[x[0]]["value"])
        need = CRAFT_NEED
        for iid, q in mine:
            take = min(q, need)
            _inv_take(uid, iid, take)
            need -= take
            if need == 0:
                break
        pool = POOL[RKEYS[RKEYS.index(rarity) + 1]]
        if not pool:
            return None
        new = random.choice(pool)
        _inv_add(uid, new)
        u = user(uid)
        if ITEMS[new]["value"] > u["best_value"]:
            _db.execute("UPDATE users SET best_value=?, best_item=? WHERE id=?",
                        (ITEMS[new]["value"], new, uid))
        _db.commit()
        return new


def daily_bonus(uid):
    """(получено_ли, монеты, серия, секунд_ожидания)"""
    with _lock:
        u = user(uid)
        now = time.time()
        wait = u["last_bonus"] + DAY - now
        if u["last_bonus"] and wait > 0:
            return (False, 0, u["streak"], int(wait))
        streak = u["streak"] + 1 if (u["last_bonus"] and now - u["last_bonus"] < DAY * 2) else 1
        coins = BONUS_BASE + BONUS_STEP * min(streak - 1, 6)
        _db.execute("UPDATE users SET balance=balance+?, streak=?, last_bonus=? WHERE id=?",
                    (coins, streak, now, uid))
        _db.commit()
        return (True, coins, streak, 0)


def use_promo(uid, code):
    """None: нет кода. 0: уже использован. -1: лимит активаций. иначе сумма."""
    code = code.strip().upper()
    with _lock:
        p = _db.execute("SELECT * FROM promos WHERE code=?", (code,)).fetchone()
        if not p or not p["active"]:
            return None
        if p["max_uses"] and p["uses"] >= p["max_uses"]:
            return -1
        try:
            _db.execute("INSERT INTO promo_used(uid, code) VALUES(?,?)", (uid, code))
        except sqlite3.IntegrityError:
            return 0
        _db.execute("UPDATE users SET balance=balance+? WHERE id=?", (p["amount"], uid))
        _db.execute("UPDATE promos SET uses=uses+1 WHERE code=?", (code,))
        _db.commit()
        return p["amount"]


def top(n=10):
    with _lock:
        rows = _db.execute("SELECT id, name, balance FROM users").fetchall()
    scored = [(r["balance"] + inv_value(r["id"]), r["id"], r["name"]) for r in rows]
    scored.sort(reverse=True)
    return scored[:n], scored


def total_users():
    with _lock:
        return _db.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]


# ---------------- v2: апгрейд, микс-крафт, вывод, оплата, конкурсы, админка ----------------
def _bump_best(uid, item):
    u = user(uid)
    if ITEMS[item]["value"] > u["best_value"]:
        _db.execute("UPDATE users SET best_value=?, best_item=? WHERE id=?",
                    (ITEMS[item]["value"], item, uid))


def _check_src(uid, src):
    """src = {item_id: qty}. Проверяет, что всё есть в инвентаре. -> (ok, error)"""
    for iid, q in src.items():
        if iid not in ITEMS or q <= 0 or inv_qty(uid, iid) < q:
            return False, "Этих предметов нет в инвентаре"
    return True, ""


def upgrade_chance(stake, target):
    if target not in ITEMS or stake <= 0:
        return 0.0
    tv = ITEMS[target]["value"]
    if tv <= stake:
        return 0.0
    return min(UPGRADE_MAX, stake / tv * UPGRADE_RTP)


def upgrade(uid, src, add, target):
    """Ставка = предметы + ⭐ с баланса. Шанс получить более дорогой предмет-цель."""
    with _lock:
        u = user(uid)
        ok, err = _check_src(uid, src)
        if not ok:
            return {"ok": False, "error": err}
        add = max(0, int(add))
        if add > u["balance"]:
            return {"ok": False, "error": "Не хватает звёзд на балансе"}
        stake = sum(ITEMS[i]["value"] * q for i, q in src.items()) + add
        if target not in ITEMS or stake <= 0:
            return {"ok": False, "error": "Выбери предмет и цель"}
        chance = upgrade_chance(stake, target)
        if chance < UPGRADE_MIN:
            return {"ok": False, "error": "Шанс слишком мал: выбери цель подешевле или добавь ставку"}
        for iid, q in src.items():
            _inv_take(uid, iid, q)
        if add:
            _db.execute("UPDATE users SET balance=balance-? WHERE id=?", (add, uid))
        hole = None
        p_h = 0.0
        if random.random() < GOLD_HOLE_P:
            p_h = min(0.05, 0.15 * chance, 1 - chance - 0.02)   # лунка только в зоне проигрыша, возврат почти не растёт
            if p_h > 0.002:
                room = 360 - chance * 360
                width = min(max(p_h * 360, 16.0), room)
                hole = {"start": chance * 360 + random.random() * (room - width), "width": width, "p": round(p_h, 4)}
        roll = random.random()
        win = roll < chance
        secret = None
        item = target if win else None
        if not win and hole and roll < chance + p_h:
            secret = _secret_drop(uid, target)
            win = True
            item = secret["item"]
        if win and item:
            _inv_add(uid, item)
            _bump_best(uid, item)
        paid = (ITEMS[item]["value"] if item else (secret or {}).get("bonus", 0)) if win else 0
        _db.execute("INSERT INTO upg_log(ts,uid,stake,chance,win,payout) VALUES(?,?,?,?,?,?)",
                    (time.time(), uid, stake, chance, int(win), paid))
        _db.commit()
        return {"ok": True, "win": win, "chance": chance, "target": target, "item": item,
                "hole": hole, "secret": secret, "balance": user(uid)["balance"]}


def _secret_drop(uid, target):
    """Секретный дроп из золотой лунки: случайный предмет от ×0.25 до ×3 цены цели.
    Половина дропов слабее цели («мусор»), треть около цели, остальное дороже (топ-дроп). Это написано в интерфейсе."""
    tv = ITEMS[target]["value"]
    r = random.random()
    lo, hi = (0.25, 0.8) if r < 0.50 else (0.8, 1.5) if r < 0.82 else (1.5, GOLD_MAX_MULT)
    mult = lo + random.random() * (hi - lo)
    cand = [i for i, it in ITEMS.items() if i != target and tv * 0.2 <= it["value"] <= tv * GOLD_MAX_MULT]
    if cand:
        want = tv * mult
        item = min(cand, key=lambda i: abs(ITEMS[i]["value"] - want) + random.random() * tv * 0.05)
        return {"item": item, "mult": round(ITEMS[item]["value"] / tv, 2), "bonus": 0}
    bonus = max(1, int(round(tv * mult)))
    _db.execute("UPDATE users SET balance=balance+? WHERE id=?", (bonus, uid))
    return {"item": None, "mult": round(mult, 2), "bonus": bonus}


def craft_mix(uid, src):
    """Крафт: от 3 до 10 предметов превращаются в один случайный, близкий по сумме стоимости."""
    with _lock:
        ok, err = _check_src(uid, src)
        if not ok:
            return {"ok": False, "error": err}
        n = sum(src.values())
        if n < CRAFT_MIN or n > CRAFT_MAX:
            return {"ok": False, "error": f"Нужно от {CRAFT_MIN} до {CRAFT_MAX} предметов"}
        total = sum(ITEMS[i]["value"] * q for i, q in src.items())
        cands = [i for i, it in ITEMS.items() if total * 0.5 <= it["value"] <= total * 1.5]
        if not cands:
            cands = sorted(ITEMS, key=lambda i: abs(ITEMS[i]["value"] - total))[:3]
        new = random.choice(cands)
        for iid, q in src.items():
            _inv_take(uid, iid, q)
        _inv_add(uid, new)
        _bump_best(uid, new)
        _db.commit()
        return {"ok": True, "item": new, "total": total}


# ---------------- подарки Flashgram ----------------
def gifts_list():
    with _lock:
        return [dict(r) for r in _db.execute("SELECT * FROM gifts ORDER BY stars, gift_id").fetchall()]


def gift_save(gift_id, stars, title="", img=""):
    with _lock:
        _db.execute("INSERT INTO gifts(gift_id,stars,title,active,img) VALUES(?,?,?,1,?) "
                    "ON CONFLICT(gift_id) DO UPDATE SET stars=CASE WHEN manual=1 THEN stars ELSE excluded.stars END, "
                    "title=CASE WHEN manual=1 THEN title WHEN excluded.title!='' THEN excluded.title ELSE title END, "
                    "img=CASE WHEN excluded.img!='' THEN excluded.img ELSE img END",
                    (str(gift_id), int(stars), title or "", img or ""))
        _db.commit()


def gift_edit(gift_id, title, stars):
    """Ручная правка названия и цены подарка (синхронизация их больше не перезаписывает)."""
    with _lock:
        _db.execute("UPDATE gifts SET title=?, stars=?, manual=1 WHERE gift_id=?", (str(title)[:40], int(stars), str(gift_id)))
        _db.commit()
    rebuild_gift_case()


def gifts_bulk(rows):
    """Массовое переименование: rows = [(gift_id, title, stars)]. Возвращает число изменённых."""
    n = 0
    with _lock:
        for gid, title, stars in rows:
            cur = _db.execute("UPDATE gifts SET title=?, stars=?, manual=1 WHERE gift_id=?", (str(title)[:40], int(stars), str(gid)))
            n += cur.rowcount
        _db.commit()
    rebuild_gift_case()
    return n


def gift_remove(gift_id):
    with _lock:
        _db.execute("DELETE FROM gifts WHERE gift_id=?", (str(gift_id),))
        _db.commit()
    rebuild_gift_case()


def _rarity_by_rank(pos, total):
    """Редкость подарка по месту в списке цен: чем дороже, тем реже."""
    f = pos / max(1, total - 1)
    return "common" if f < 0.40 else "rare" if f < 0.65 else "epic" if f < 0.82 else "legend" if f < 0.94 else "mythic"


def _pick_even(lst, k):
    if k >= len(lst):
        return list(lst)
    if k == 1:
        return [lst[len(lst) // 2]]
    return [lst[round(i * (len(lst) - 1) / (k - 1))] for i in range(k)]


FARM_PRICE = 100
FARM_WORDS = ("кольц", "алмаз", "сердц", "мишк", "ring", "diamond", "heart", "bear")
FARM_MAX = 150                      # в фарм-кейс идут подарки не дороже
NFT_FG_MIN, NFT_FG_MAX = 150, 1500  # обычные подарки, которые добавляются к 4 NFT в кейс за 500


# id, название, категория, цена, палитра, мин. и макс. цена подарка, сколько подарков, приоритет колец/алмазов/сердец, NFT (all/range/None)
LOVE_WORDS = ("heart", "love", "rose", "ring", "bouquet", "cupid", "letter", "kiss", "сердц", "роз", "кольц", "любов", "букет")
PARTY_WORDS = ("cake", "balloon", "popper", "champagne", "candle", "sparkler", "party", "cheers", "торт", "шар", "шампан", "свеч", "салют", "бенгаль")
ZOO_WORDS = ("bear", "cat", "dog", "unicorn", "bunny", "rabbit", "panda", "fox", "tiger", "мишк", "кот", "собак", "единорог", "заяц", "панда")
ROYAL_WORDS = ("crown", "trophy", "diamond", "ring", "gem", "rocket", "корон", "кубок", "алмаз", "бриллиант", "ракет")
# id, название, категория, цена, палитра, мин. и макс. цена подарка, сколько подарков, предпочитаемые слова (True = слова фарма), NFT (all/range/None)
CASE_DEFS = [
    ("mini", "Мини", "cheap", 45, "cyan", 0, 60, 8, False, None),
    ("farm", "Фарм", "cheap", FARM_PRICE, "magenta", 0, FARM_MAX, 10, True, None),
    ("love", "Любовь", "cheap", 160, "pink", 20, 400, 9, LOVE_WORDS, "all"),
    ("party", "Вечеринка", "cheap", 240, "orange", 40, 600, 9, PARTY_WORDS, "all"),
    ("classic", "Классика", "cheap", 350, "blue", 40, 700, 10, False, "all"),
    ("zoo", "Зверинец", "mix", 550, "lime", 100, 1200, 9, ZOO_WORDS, "all"),
    ("nft", "NFT-подарки", "mix", NFT_CASE_PRICE, "gold", NFT_FG_MIN, NFT_FG_MAX, 6, False, "all"),
    ("premium", "Премиум", "mix", 1400, "purple", 300, 3000, 10, False, "all"),
    ("royal", "Королевский", "pro", 2800, "royal", 500, 6000, 10, ROYAL_WORDS, "all"),
    ("gta6", "GTA 6", "pro", 4200, "gold", 600, 10 ** 9, 9, False, "all"),
    ("elite", "Элита", "pro", 7000, "gold", 1500, 10 ** 9, 10, False, "all"),
    ("legend", "Легенда", "pro", 10000, "red", 3000, 10 ** 9, 8, False, "all"),
]


def _uniq(lst):
    seen, out = set(), []
    for g in lst:
        k = (g["title"], g["stars"])
        if k not in seen:
            seen.add(k)
            out.append(g)
    return out


GIFT_MAX_STARS = 1_000_000     # подарок дороже этого считается ошибкой данных и в кейсы/апгрейд не попадает


def gift_set_active(gift_id, active):
    with _lock:
        _db.execute("UPDATE gifts SET active=? WHERE gift_id=?", (1 if active else 0, str(gift_id)))
        _db.commit()
    rebuild_gift_case()


# ---------------- правила подарков (название / цена / скрыть) ----------------
GIFT_RULES_FILE = os.path.join(DATA_DIR, "gift_rules.json")
DEFAULT_GIFT_RULES = [
    # match: слова из названия подарка (регистр не важен, '=слово' - название целиком); name/stars: что выставить; hide: убрать из игры
    # if_price: правило сработает и для подарка без нормального названия («Подарок за 1000 ⭐»), если его цена ровно такая
    {"match": ["telegram pin", "tg pin", "телеграм пин", "тг пин", "=pin", "=пин"], "hide": True},
    {"match": ["pacifier", "соска", "пустышк", "bling binky", "binky", "блинг бинки", "бинки", "blingbinky", "🍼"], "name": "Pacifier", "stars": 1000, "if_price": 1000},
    {"match": ["happy b", "b-day", "bday", "birthday", "день рожд", "днём рожд", "днем рожд", "свеч", "candle", "🕯"], "name": "Happy B-Day", "stars": 350, "if_price": 350},
    {"match": ["party sparkler", "sparkler", "бенгальск", "салют", "фейерверк", "firework"], "name": "Party Sparkler"},
]


def gift_rules_load():
    try:
        with open(GIFT_RULES_FILE, encoding="utf-8") as f:
            rules = json.load(f)
        if isinstance(rules, list):
            dflt = {"Bling Binky": DEFAULT_GIFT_RULES[1], "B-day Candle": DEFAULT_GIFT_RULES[2]}
            changed = False
            for n, r in enumerate(rules):      # прежние названия (Bling Binky, B-day Candle) -> Pacifier, Happy B-Day
                if r.get("name") in dflt:
                    rules[n] = dict(dflt[r["name"]])
                    changed = True
            if changed:
                gift_rules_save(rules)
            return rules
    except Exception:
        pass
    gift_rules_save(DEFAULT_GIFT_RULES)
    return [dict(r) for r in DEFAULT_GIFT_RULES]


def gift_rules_save(rules):
    with open(GIFT_RULES_FILE, "w", encoding="utf-8") as f:
        json.dump(rules, f, ensure_ascii=False, indent=1)


def _kw_hit(title, kw):
    """'=слово' - название целиком; слова до 3 букв ('tg', 'пин') - только как отдельное слово; остальное - часть названия."""
    t = " ".join((title or "").lower().split())
    k = " ".join(str(kw).lower().split())
    if not k:
        return False
    if k.startswith("="):
        return t == k[1:].strip()
    if len(k) <= 3 and k.isalpha():
        return re.search(r"(?<![a-zа-яё0-9])" + re.escape(k) + r"(?![a-zа-яё0-9])", t) is not None
    return k in t


_GENERIC = re.compile(r"(подарок|gift)\s*(за|for)?\s*\d+|за\s*\d+\s*⭐?\s*$", re.I)


def gift_rule_for(title, rules=None, gift_id=None, stars=None):
    """Правило подарка: по словам из названия (match), по ID подарка (ids) или по цене (if_price) для подарка без названия."""
    for i, r in enumerate(rules if rules is not None else gift_rules_load()):
        if gift_id is not None and str(gift_id) in [str(x) for x in r.get("ids", [])]:
            return i, r
        if any(_kw_hit(title, kw) for kw in r.get("match", [])):
            return i, r
        if r.get("if_price") and stars is not None and int(stars) == int(r["if_price"]) and _GENERIC.search(title or ""):
            return i, r
    return None, None


def apply_gift_rules():
    """Применяет правила к подаркам в базе: переименование, цена (ручная правка не перезаписывается синхронизацией), скрытие."""
    rules = gift_rules_load()
    changed = 0
    with _lock:
        for g in [dict(r) for r in _db.execute("SELECT * FROM gifts").fetchall()]:
            i, r = gift_rule_for(g["title"], rules, g["gift_id"], g["stars"])
            if r is None:
                continue
            if r.get("hide"):
                if g["active"]:
                    _db.execute("UPDATE gifts SET active=0 WHERE gift_id=?", (g["gift_id"],))
                    changed += 1
                continue
            title = str(r.get("name") or g["title"])[:40]
            stars = int(r.get("stars") or g["stars"])
            if (g["title"], g["stars"], g["active"], g["manual"]) != (title, stars, 1, 1):
                _db.execute("UPDATE gifts SET title=?, stars=?, active=1, manual=1 WHERE gift_id=?",
                            (title, stars, g["gift_id"]))
                changed += 1
        _db.commit()
    return changed


def gifts_unhide(match_words, ids=()):
    """Возвращает в игру подарки, которые были скрыты правилом (после удаления правила)."""
    with _lock:
        for g in [dict(r) for r in _db.execute("SELECT * FROM gifts WHERE active=0").fetchall()]:
            if str(g["gift_id"]) in [str(x) for x in ids] or any(_kw_hit(g["title"], kw) for kw in match_words):
                _db.execute("UPDATE gifts SET active=1 WHERE gift_id=?", (g["gift_id"],))
        _db.commit()


def gift_rules_report():
    """Для админки: что делает каждое правило и какие подарки под него попали."""
    rules = gift_rules_load()
    gifts = gifts_list()
    out = []
    for i, r in enumerate(rules):
        hits = []
        for g in gifts:
            j, rr = gift_rule_for(g["title"], rules, g["gift_id"], g["stars"])
            if j == i:
                hits.append({"gift_id": g["gift_id"], "title": g["title"], "stars": g["stars"]})
        out.append({"i": i, "match": r.get("match", []), "ids": r.get("ids", []), "name": r.get("name", ""),
                    "stars": r.get("stars") or 0, "hide": bool(r.get("hide")), "hits": hits})
    return out


# подарки, которые должны быть в игре всегда (если в каталоге Flashgram их нет, добавляются вручную; настоящий подарок заменяет этот)
SEED_GIFTS = [("seed.pacifier", "Pacifier", 1000), ("seed.happybday", "Happy B-Day", 350)]
NFT_ALIASES = {"wreath": ("венок",), "pendant": ("кулон", "подвеска"), "durovscap": ("кепкадурова", "шапкадурова", "durovcap"),
               "pepe": ("пепе", "лягушка")}


def _norm(t):
    return re.sub(r"[^a-zа-яё0-9]", "", (t or "").lower())


def _seed_gifts():
    with _lock:
        rows = [dict(r) for r in _db.execute("SELECT * FROM gifts").fetchall()]
        for gid, title, stars in SEED_GIFTS:
            real = [g for g in rows if _norm(g["title"]) == _norm(title) and not str(g["gift_id"]).startswith("seed.")]
            if real:
                _db.execute("DELETE FROM gifts WHERE gift_id=?", (gid,))
            elif not any(g["gift_id"] == gid for g in rows):
                _db.execute("INSERT INTO gifts(gift_id,stars,title,active,img,manual) VALUES(?,?,?,1,'',1)", (gid, stars, title))
        _db.commit()


def _dedupe_gifts(gl):
    """Один и тот же подарок должен быть в игре один раз: NFT (Wreath, Pendant, Durov's Cap, Pepe) и совпадающие по названию
    подарки Flashgram склеиваются. Возвращает (список без повторов, {старый предмет: оставшийся}) для переноса инвентаря."""
    import gifts as _g
    nft = {}
    for iid in _nft_ids:
        n = _norm(ITEMS[iid]["name"])
        nft[n] = iid
        for al in NFT_ALIASES.get(n, ()):
            nft[_norm(al)] = iid
    keep, move = {}, {}
    for g in sorted(gl, key=lambda x: (not _g.lottie_exists(x["gift_id"]), str(x["gift_id"]).startswith("seed."), -x["stars"], str(x["gift_id"]))):
        n = _norm(g["title"])
        iid = f"fg.{g['gift_id']}"
        hit = nft.get(n) or next((v for k, v in nft.items() if len(k) >= 4 and n and (k in n or (len(n) >= 4 and n in k))), None)
        if hit:
            move[iid] = hit
        elif n and n in keep:
            move[iid] = f"fg.{keep[n]['gift_id']}"
        else:
            keep[n or iid] = g
    return [g for g in gl if f"fg.{g['gift_id']}" not in move], move


def _move_inventory(move):
    if not move:
        return
    with _lock:
        for old, new in move.items():
            for r in _db.execute("SELECT uid, qty FROM inv WHERE item=? AND qty>0", (old,)).fetchall():
                _inv_add(r["uid"], new, r["qty"])
            _db.execute("DELETE FROM inv WHERE item=?", (old,))
        _db.commit()


def rebuild_gift_case():
    """Все подарки Flashgram -> предметы (апгрейд, крафт, вывод). Кейсы только два:
    «Фарм» (75 ⭐: кольца, алмазы, сердечки, мишки и прочая мелочь) и «NFT-подарки» (500 ⭐)."""
    import gifts as _g
    try:
        apply_gift_rules()
        _seed_gifts()
    except Exception as e:
        print("Правила подарков:", e)
    gl = [g for g in gifts_list() if g["active"] and 0 < g["stars"] <= GIFT_MAX_STARS]   # нереальные цены (миллиарды) в игру не попадают
    gl, _moved = _dedupe_gifts(gl)
    try:
        _move_inventory(_moved)       # у игроков предмет-дубль превращается в оставшийся: ничего не пропадает
    except Exception as e:
        print("Перенос дублей:", e)
    for iid in [i for i in ITEMS if i.startswith("fg.")]:
        ITEMS.pop(iid, None)
    for k in RKEYS:
        POOL[k] = [i for i in POOL[k] if not i.startswith("fg.")]
    for cid in ["flashgram"] + [d[0] for d in CASE_DEFS]:
        CASES.pop(cid, None)
        if cid in CASE_ORDER:
            CASE_ORDER.remove(cid)
    order = []
    gl.sort(key=lambda g: (g["stars"], g["gift_id"]))
    for n, g in enumerate(gl):
        r = _rarity_by_rank(n, len(gl))
        iid = f"fg.{g['gift_id']}"
        title = g["title"] or f"Подарок за {g['stars']}"
        it = {"id": iid, "name": title, "shape": "gift", "rarity": r, "value": g["stars"],
              "case": "flashgram", "pal": "gold", "gift_id": g["gift_id"], "img": g.get("img") or ""}
        if _g.lottie_exists(g["gift_id"]):
            it["lfg"] = _g.name_of(g["gift_id"])
        if _g.video_file(g["gift_id"]):
            it["vid"] = _g.video_file(g["gift_id"])
        ITEMS[iid] = it
        POOL[r].append(iid)
    for cid, name, cat, pr, pal, lo, hi, cnt, prefer, nft in CASE_DEFS:
        cands = _uniq([x for x in gl if lo <= x["stars"] <= hi])
        only = None
        if cid in ONLY_NAMES:
            nm = {_norm(w) for w in ONLY_NAMES[cid]}
            only = _uniq([x for x in gl if _norm(x["title"]) in nm and x["stars"] <= ONLY_MAX.get(cid, 10 ** 9)])
        if only and len(only) >= 3:
            pick = only
            prefer = False
        elif prefer:
            words = FARM_WORDS if prefer is True else prefer
            pref = [x for x in cands if any(w in (x["title"] or "").lower() for w in words)]
            pick = _pick_even(pref, cnt)
            if len(pick) < cnt:
                pick += _pick_even([x for x in cands if x not in pick], cnt - len(pick))
        else:
            pick = _pick_even(cands, cnt)
        pick.sort(key=lambda x: x["stars"])
        if only and len(only) >= 3:
            floor = min(x["stars"] for x in pick)
            pr = max(pr, int(-(-floor / 0.75 // 5) * 5))        # цена кейса не ниже дешёвого предмета / 0.75: иначе кейс всегда в плюс
        ids = [i for i in _nft_ids if nft == "all" or (nft == "range" and lo <= ITEMS[i]["value"] <= hi)]
        ids += [f"fg.{x['gift_id']}" for x in pick]
        if len(set(ids)) < 3:
            continue
        CASES[cid] = {"id": cid, "name": name, "cat": cat, "price": pr, "pal": pal, "items": ids,
                      "chances": value_chances(ids, pr, fixed=nft_fixed(cid, ids, pr))}
        order.append(cid)
    CASE_ORDER[:] = order


def case_chances_for(ids, iid):
    present = {ITEMS[x]["rarity"] for x in ids}
    total = sum(RINFO[r][3] for r in present)
    r = ITEMS[iid]["rarity"]
    n = sum(1 for x in ids if ITEMS[x]["rarity"] == r)
    return RINFO[r][3] / total * 100 / n


# ---------------- статистика и игроки для админки ----------------
def stats():
    with _lock:
        q = lambda sql: _db.execute(sql).fetchone()[0] or 0
        day = time.time() - DAY
        return {
            "users": q("SELECT COUNT(*) FROM users"),
            "new_day": q(f"SELECT COUNT(*) FROM users WHERE joined>{day}"),
            "balance": q("SELECT SUM(balance) FROM users"),
            "opened": q("SELECT SUM(opened) FROM users"),
            "paid": q("SELECT SUM(stars) FROM payments"),
            "paid_day": q(f"SELECT SUM(stars) FROM payments WHERE ts>{day}"),
            "wd_ok": q("SELECT COUNT(*) FROM star_wd WHERE status='ok'"),
            "wd_fail": q("SELECT COUNT(*) FROM star_wd WHERE status='fail'"),
            "wd_sum": q("SELECT SUM(stars) FROM star_wd WHERE status='ok'"),
            "banned": q("SELECT COUNT(*) FROM banned"),
            "upg_total": q("SELECT COUNT(*) FROM upg_log"),
            "upg_wins": q("SELECT SUM(win) FROM upg_log"),
            "upg_stake": q("SELECT SUM(stake) FROM upg_log"),
            "upg_payout": q("SELECT SUM(payout) FROM upg_log"),
        }


def players(query="", limit=20):
    with _lock:
        query = (query or "").strip()
        if query.isdigit():
            rows = _db.execute("SELECT id,name,balance,opened,joined FROM users WHERE id=?", (int(query),))
        elif query:
            rows = _db.execute("SELECT id,name,balance,opened,joined FROM users WHERE name LIKE ? "
                               "ORDER BY joined DESC LIMIT ?", (f"%{query}%", limit))
        else:
            rows = _db.execute("SELECT id,name,balance,opened,joined FROM users ORDER BY joined DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows.fetchall()]


def all_user_ids():
    with _lock:
        return [r[0] for r in _db.execute("SELECT id FROM users").fetchall()]


def credit_stars(uid, stars, charge_id):
    """Зачисляет оплаченные Flashgram Stars. Повторная доставка платежа не зачисляется дважды."""
    with _lock:
        try:
            _db.execute("INSERT INTO payments(charge_id,uid,stars,ts) VALUES(?,?,?,?)",
                        (charge_id, uid, stars, time.time()))
        except sqlite3.IntegrityError:
            return None
        _db.execute("UPDATE users SET balance=balance+? WHERE id=?", (stars, uid))
        _db.commit()
        return user(uid)["balance"]


def _tick_contests():
    """Завершает истёкшие конкурсы: случайный участник получает приз, создаётся следующий."""
    now = time.time()
    rows = _db.execute("SELECT * FROM contests WHERE done=0 AND ends<=?", (now,)).fetchall()
    for c in rows:
        part = [r["uid"] for r in _db.execute("SELECT uid FROM contest_join WHERE cid=?", (c["id"],))]
        wid, wname = None, None
        if part:
            wid = random.choice(part)
            wname = (_row(wid)["name"] if _row(wid) else "") or "Игрок"
            _db.execute("UPDATE users SET balance=balance+? WHERE id=?", (c["prize"], wid))
        _db.execute("UPDATE contests SET done=1, winner_id=?, winner_name=? WHERE id=?",
                    (wid, wname, c["id"]))
        _db.execute("INSERT INTO contests(title,prize,ends,period) VALUES(?,?,?,?)",
                    (c["title"], c["prize"], now + c["period"], c["period"]))
    if rows:
        _db.commit()


def contests(uid):
    with _lock:
        _tick_contests()
        out = []
        for c in _db.execute("SELECT * FROM contests WHERE done=0 ORDER BY ends").fetchall():
            n = _db.execute("SELECT COUNT(*) k FROM contest_join WHERE cid=?", (c["id"],)).fetchone()["k"]
            me = _db.execute("SELECT 1 FROM contest_join WHERE cid=? AND uid=?", (c["id"], uid)).fetchone()
            out.append({"id": c["id"], "title": c["title"], "prize": c["prize"], "ends": c["ends"],
                        "players": n, "joined": bool(me)})
        last = _db.execute("SELECT title, prize, winner_name FROM contests WHERE done=1 AND "
                           "winner_id IS NOT NULL ORDER BY id DESC LIMIT 5").fetchall()
        return out, [dict(r) for r in last]


def contest_join(uid, cid):
    with _lock:
        c = _db.execute("SELECT * FROM contests WHERE id=? AND done=0", (cid,)).fetchone()
        if not c or c["ends"] <= time.time():
            return False
        _db.execute("INSERT OR IGNORE INTO contest_join(cid,uid) VALUES(?,?)", (cid, uid))
        _db.commit()
        return True


def contest_draw_now(cid):
    """Админ: завершить конкурс сейчас."""
    with _lock:
        _db.execute("UPDATE contests SET ends=? WHERE id=? AND done=0", (time.time() - 1, cid))
        _db.commit()
        _tick_contests()


def contest_add(title, prize, hours):
    with _lock:
        _db.execute("INSERT INTO contests(title,prize,ends,period) VALUES(?,?,?,?)",
                    (title, int(prize), time.time() + hours * 3600, hours * 3600))
        _db.commit()


def admin_reset_timers(uid):
    with _lock:
        user(uid)
        _db.execute("UPDATE users SET free_last=0, welcome=0, last_bonus=0 WHERE id=?", (uid,))
        _db.commit()


def admin_set_balance(uid, amount):
    with _lock:
        user(uid)
        _db.execute("UPDATE users SET balance=? WHERE id=?", (int(amount), uid))
        _db.commit()


def admin_clear_inv(uid):
    with _lock:
        _db.execute("DELETE FROM inv WHERE uid=?", (uid,))
        _db.commit()


def admin_give_item(uid, item, qty=1):
    with _lock:
        if item not in ITEMS:
            return False
        user(uid)
        _inv_add(uid, item, max(1, min(int(qty), 99)))
        _bump_best(uid, item)
        _db.commit()
        return True


def place(uid):
    _, allrows = top(10 ** 9)
    return next((i + 1 for i, r in enumerate(allrows) if r[1] == uid), None)


# ---------------- админ: настройки, промокоды, баны, аналитика ----------------
# имя: (минимум, максимум, целое?)
SETTINGS = {
    "UPGRADE_RTP": (0.3, 1.5, False), "UPGRADE_MAX": (0.1, 0.95, False), "UPGRADE_MIN": (0.0, 0.5, False),
    "GOLD_HOLE_P": (0.0, 1.0, False), "BONUS_BASE": (0, 1000, True), "BONUS_STEP": (0, 500, True),
    "REF_BONUS": (0, 5000, True), "START_BALANCE": (0, 100000, True),
    "CASE_RTP": (0.2, 1.0, False), "CASE_MIN_K": (0.0, 4.0, False),
}


def _load_settings():
    for k, (lo, hi, is_int) in SETTINGS.items():
        row = _db.execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone()
        if row is not None:
            globals()[k] = int(row[0]) if is_int else float(row[0])


def settings_get():
    return {k: globals()[k] for k in SETTINGS}


def settings_set(k, v):
    if k not in SETTINGS:
        return False
    lo, hi, is_int = SETTINGS[k]
    v = max(lo, min(hi, float(v)))
    v = int(round(v)) if is_int else round(v, 4)
    with _lock:
        _db.execute("INSERT OR REPLACE INTO settings(k, v) VALUES(?,?)", (k, v))
        _db.commit()
        globals()[k] = v
        if k in ("CASE_RTP", "CASE_MIN_K"):
            recompute_chances()
    return True


def settings_reset():
    with _lock:
        _db.execute("DELETE FROM settings")
        _db.commit()
    defaults = {"UPGRADE_RTP": 0.70, "UPGRADE_MAX": 0.70, "CASE_RTP": 0.60, "CASE_MIN_K": 1.1, "UPGRADE_MIN": 0.02, "GOLD_HOLE_P": 0.15,
                "BONUS_BASE": 10, "BONUS_STEP": 5, "REF_BONUS": 25, "START_BALANCE": 100}
    globals().update(defaults)
    recompute_chances()


def promo_list():
    with _lock:
        return [dict(r) for r in _db.execute("SELECT * FROM promos ORDER BY rowid DESC").fetchall()]


def promo_add(code, amount, max_uses=0):
    code = code.strip().upper()[:20]
    if not code or amount <= 0:
        return False
    with _lock:
        _db.execute("INSERT OR REPLACE INTO promos(code, amount, max_uses, uses, active) VALUES(?,?,?,"
                    "COALESCE((SELECT uses FROM promos WHERE code=?),0),1)", (code, amount, max(0, max_uses), code))
        _db.commit()
    return True


def promo_del(code):
    with _lock:
        _db.execute("DELETE FROM promos WHERE code=?", (code.strip().upper(),))
        _db.commit()


def is_banned(uid):
    with _lock:
        return _db.execute("SELECT 1 FROM banned WHERE uid=?", (uid,)).fetchone() is not None


def ban(uid, reason=""):
    with _lock:
        _db.execute("INSERT OR REPLACE INTO banned(uid, reason, ts) VALUES(?,?,?)", (uid, reason[:80], time.time()))
        _db.commit()


def unban(uid):
    with _lock:
        _db.execute("DELETE FROM banned WHERE uid=?", (uid,))
        _db.commit()


def banned_list():
    with _lock:
        return [dict(r) for r in _db.execute(
            "SELECT b.uid, b.reason, b.ts, u.name FROM banned b LEFT JOIN users u ON u.id=b.uid ORDER BY b.ts DESC")]


def give_all(amount):
    with _lock:
        cur = _db.execute("UPDATE users SET balance=balance+?", (amount,))
        _db.commit()
        return cur.rowcount


def players_top(limit=10):
    with _lock:
        return [dict(r) for r in _db.execute(
            "SELECT id,name,balance,opened,joined FROM users ORDER BY balance DESC LIMIT ?", (limit,))]


def player_info(uid):
    with _lock:
        u = _db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if not u:
            return None
        ug = _db.execute("SELECT COUNT(*), COALESCE(SUM(win),0), COALESCE(SUM(stake),0), COALESCE(SUM(payout),0) "
                         "FROM upg_log WHERE uid=?", (uid,)).fetchone()
        paid = _db.execute("SELECT COALESCE(SUM(stars),0) FROM payments WHERE uid=?", (uid,)).fetchone()[0]
    return {"id": u["id"], "name": u["name"], "balance": u["balance"], "opened": u["opened"], "refs": u["refs"],
            "joined": u["joined"], "streak": u["streak"], "inv_value": inv_value(uid), "paid": paid,
            "upg": {"n": ug[0], "wins": ug[1], "stake": ug[2], "payout": ug[3]}, "banned": is_banned(uid)}


def payments_recent(limit=30):
    with _lock:
        return [dict(r) for r in _db.execute(
            "SELECT p.uid, p.stars, p.ts, u.name FROM payments p LEFT JOIN users u ON u.id=p.uid "
            "ORDER BY p.ts DESC LIMIT ?", (limit,))]


def series(days=7):
    now = time.time()
    start = now - days * DAY
    users, paid = [0] * days, [0] * days
    with _lock:
        for (j,) in _db.execute("SELECT joined FROM users WHERE joined>?", (start,)).fetchall():
            users[min(days - 1, int((j - start) // DAY))] += 1
        for ts, st in _db.execute("SELECT ts, stars FROM payments WHERE ts>?", (start,)).fetchall():
            paid[min(days - 1, int((ts - start) // DAY))] += st
    return {"users": users, "paid": paid}


# ---------------- вывод звёзд (метод Bot API withdrawStarBalance) ----------------
def wd_begin(uid, stars):
    """Списывает звёзды с баланса игрока и создаёт запись о выводе (status=pending). Дальше сервер вызывает withdrawStarBalance
    и закрывает запись через wd_finish. Для uid=0 (тест из админки) баланс игрока не трогается."""
    try:
        stars = int(stars)
    except (TypeError, ValueError):
        return {"ok": False, "error": "Неверная сумма"}
    if stars < WD_MIN:
        return {"ok": False, "error": f"Минимум для вывода: {fmt(WD_MIN)} ⭐"}
    with _lock:
        if uid:
            if is_banned(uid):
                return {"ok": False, "error": "Аккаунт заблокирован"}
            if user(uid)["balance"] < stars:
                return {"ok": False, "error": "Не хватает звёзд на балансе"}
            _db.execute("UPDATE users SET balance=balance-? WHERE id=?", (stars, uid))
        cur = _db.execute("INSERT INTO star_wd(uid,stars,ts) VALUES(?,?,?)", (uid, stars, time.time()))
        _db.commit()
        return {"ok": True, "id": cur.lastrowid, "stars": stars}


def wd_finish(wid, ok, resp):
    """ok=True: вывод принят API. ok=False: звёзды возвращаются на баланс игрока. resp — ответ API или текст ошибки."""
    with _lock:
        w = _db.execute("SELECT * FROM star_wd WHERE id=?", (wid,)).fetchone()
        if not w or w["status"] != "pending":
            return None
        if not ok and w["uid"]:
            _db.execute("UPDATE users SET balance=balance+? WHERE id=?", (w["stars"], w["uid"]))
        _db.execute("UPDATE star_wd SET status=?, resp=?, done_ts=? WHERE id=?",
                    ("ok" if ok else "fail", str(resp)[:300], time.time(), wid))
        _db.commit()
        return dict(w)


def wd_list(uid=None, limit=30):
    with _lock:
        if uid is None:
            rows = _db.execute("SELECT w.*, u.name FROM star_wd w LEFT JOIN users u ON u.id=w.uid ORDER BY w.id DESC LIMIT ?", (limit,))
        else:
            rows = _db.execute("SELECT * FROM star_wd WHERE uid=? ORDER BY id DESC LIMIT ?", (uid, limit))
        return [dict(r) for r in rows.fetchall()]


# ---------------- платежи и баланс бота (админка) ----------------
def payments_summary(limit=100):
    """Кто сколько купил (по пользователям) и последние транзакции."""
    with _lock:
        by = [dict(r) for r in _db.execute(
            "SELECT p.uid, u.name, SUM(p.stars) total, COUNT(*) n, MAX(p.ts) last FROM payments p "
            "LEFT JOIN users u ON u.id=p.uid GROUP BY p.uid ORDER BY total DESC LIMIT 50")]
        recent = [dict(r) for r in _db.execute(
            "SELECT p.uid, p.stars, p.ts, p.charge_id, u.name FROM payments p LEFT JOIN users u ON u.id=p.uid "
            "ORDER BY p.ts DESC LIMIT ?", (limit,))]
        tot = _db.execute("SELECT COALESCE(SUM(stars),0), COUNT(*) FROM payments").fetchone()
        return {"by_user": by, "recent": recent, "paid_total": tot[0], "paid_count": tot[1]}


def estimate_bot_stars():
    """Оценка баланса бота, если API не отдаёт getMyStarBalance: пополнения минус успешные выводы."""
    with _lock:
        paid = _db.execute("SELECT COALESCE(SUM(stars),0) FROM payments").fetchone()[0]
        out = _db.execute("SELECT COALESCE(SUM(stars),0) FROM star_wd WHERE status='ok'").fetchone()[0]
        return int(paid - out)


def feed_recent(limit=20):
    """Живая лента: кому что выпало и из какого кейса."""
    with _lock:
        rows = _db.execute("SELECT name, case_id, item, value, ts FROM live_feed ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        _db.execute("DELETE FROM live_feed WHERE id < (SELECT COALESCE(MAX(id),0) - 500 FROM live_feed)")
        _db.commit()
    return [{"name": r["name"], "case": r["case_id"], "case_name": (CASES.get(r["case_id"]) or {}).get("name", ""),
             "item": r["item"], "value": r["value"], "ts": r["ts"],
             "top": r["case_id"] in CASES and CASES[r["case_id"]]["price"] > 0 and r["value"] >= CASES[r["case_id"]]["price"]}
            for r in rows if r["item"] in ITEMS]


# ---------------- вывод NFT-подарков (аккаунт Gift Battle) ----------------
# какие слова в названии подарка на аккаунте соответствуют предмету игры
NFT_KEYWORDS = {"nft.pepe": ("pepe", "пепе"), "nft.pendant": ("pendant", "locket", "кулон"),
                "nft.wreath": ("wreath", "венок"), "nft.durovcap": ("durov", "cap", "кепк", "дуров")}


def _nft_words(item):
    """(точные имена, синонимы). Имя предмета должно совпасть целиком (чтобы «Heart» не принял «Sparkling Heart»),
    синонимы (слова из правил подарков, NFT-алиасы) ищутся как часть названия."""
    it = ITEMS.get(item) or {}
    exact = {_norm(it.get("name", ""))}
    syn = list(NFT_KEYWORDS.get(item, ()))
    try:
        i, r = gift_rule_for(it.get("name", ""), None, None, None)
        if r:
            syn += [w.lstrip("=") for w in r.get("match", []) if len(w.lstrip("=")) >= 4]
            exact.add(_norm(r.get("name", "")))
    except Exception:
        pass
    n = _norm(it.get("name", ""))
    for k, al in NFT_ALIASES.items():
        if k == n:
            syn += list(al)
    return {e for e in exact if len(e) >= 3}, [w for w in {_norm(w) for w in syn} if len(w) >= 3]


def nft_alias_list(item=None):
    with _lock:
        if item:
            rows = _db.execute("SELECT token FROM nft_alias WHERE item=?", (item,)).fetchall()
        else:
            rows = _db.execute("SELECT item, token FROM nft_alias").fetchall()
        return [r[0] for r in rows] if item else [dict(r) for r in rows]


def nft_bind(item, gift):
    """Админ привязывает подарок со склада к предмету игры: запоминаем его ID коллекции / имя в ссылке / модель.
    Нужно, когда на аккаунте подарок называется не так, как в игре (например просто «Gift»)."""
    if item not in ITEMS:
        return None
    toks = []
    if gift.get("gift_id"):
        toks.append(f"id:{gift['gift_id']}")
    slug = re.sub(r"-?\d+$", "", gift.get("slug", "") or "")
    if slug:
        toks.append("slug:" + _norm(slug))
    if not toks and gift.get("model"):
        toks.append("model:" + _norm(gift["model"]))
    if not toks and gift.get("title"):
        toks.append("title:" + _norm(gift["title"]))
    with _lock:
        for t in toks:
            _db.execute("INSERT OR IGNORE INTO nft_alias(item,token) VALUES(?,?)", (item, t))
        _db.commit()
    return toks


def nft_unbind(item):
    with _lock:
        _db.execute("DELETE FROM nft_alias WHERE item=?", (item,))
        _db.commit()


def nft_match(item, gifts, want_model=""):
    """Подарки со склада, подходящие предмету: по привязке админа, по ID подарка Flashgram, по названию/ссылке/модели."""
    it = ITEMS.get(item) or {}
    gid = str(it.get("gift_id") or "")
    toks = set(nft_alias_list(item))
    exact, words = _nft_words(item)
    out = []
    for g in gifts:
        gg = str(g.get("gift_id") or "")
        hay = _norm(" ".join(str(g.get(k, "")) for k in ("title", "slug", "model", "symbol")))
        hit = bool(gid and gg and gg == gid)
        if not hit and toks:
            hit = (f"id:{gg}" in toks) or any(t.startswith("slug:") and t[5:] and t[5:] == _norm(re.sub(r"-?\d+$", "", g.get("slug", "") or "")) for t in toks) \
                or any(t.startswith("model:") and t[6:] == _norm(g.get("model", "")) for t in toks) \
                or any(t.startswith("title:") and t[6:] == _norm(g.get("title", "")) for t in toks)
        if not hit:
            names = {_norm(g.get("title", "")), _norm(re.sub(r"-?\d+$", "", g.get("slug", "") or "")), _norm(g.get("model", ""))}
            hit = bool(exact & names) or any(w in hay for w in words)
        if not hit:
            continue
        if want_model and g.get("model", "").lower() != want_model.lower():
            continue
        out.append(g)
    return out


def set_username(uid, username):
    """Ник игрока запоминаем только из доверенных апдейтов бота (не из запросов mini app)."""
    username = (username or "").lstrip("@")
    if not username:
        return
    with _lock:
        _db.execute("INSERT OR REPLACE INTO usernames(uid,username,ts) VALUES(?,?,?)", (uid, username, time.time()))
        _db.commit()


def get_username(uid):
    with _lock:
        r = _db.execute("SELECT username FROM usernames WHERE uid=?", (uid,)).fetchone()
        return r["username"] if r else ""


def nft_add(uid, item, want_model=""):
    """Забирает NFT из инвентаря игрока и ставит заявку в очередь (status=queued)."""
    if item not in ITEMS:
        return {"ok": False, "error": "Нет такого предмета"}
    with _lock:
        if is_banned(uid):
            return {"ok": False, "error": "Аккаунт заблокирован"}
        if inv_qty(uid, item) < 1:
            return {"ok": False, "error": "Нет такого предмета"}
        _inv_take(uid, item, 1)
        cur = _db.execute("INSERT INTO nft_wd(uid,item,username,want_model,ts) VALUES(?,?,?,?,?)",
                          (uid, item, get_username(uid), want_model or "", time.time()))
        _db.commit()
        return {"ok": True, "id": cur.lastrowid}


def nft_claim(wid):
    """Атомарно переводит queued -> sending, чтобы один подарок не ушёл дважды."""
    with _lock:
        cur = _db.execute("UPDATE nft_wd SET status='sending' WHERE id=? AND status='queued'", (wid,))
        _db.commit()
        if not cur.rowcount:
            return None
        return dict(_db.execute("SELECT * FROM nft_wd WHERE id=?", (wid,)).fetchone())


def nft_finish(wid, ok, note="", gift="", requeue=False):
    """ok: подарок ушёл. Иначе: requeue=True вернёт заявку в очередь, requeue=False вернёт предмет игроку."""
    with _lock:
        w = _db.execute("SELECT * FROM nft_wd WHERE id=?", (wid,)).fetchone()
        if not w or w["status"] not in ("sending", "queued"):
            return None
        if ok:
            _db.execute("UPDATE nft_wd SET status='done', gift=?, note=?, done_ts=? WHERE id=?", (gift, note[:200], time.time(), wid))
        elif requeue:
            _db.execute("UPDATE nft_wd SET status='queued', note=? WHERE id=?", (note[:200], wid))
        else:
            _inv_add(w["uid"], w["item"], 1)
            _db.execute("UPDATE nft_wd SET status='fail', note=?, done_ts=? WHERE id=?", (note[:200], time.time(), wid))
        _db.commit()
        return dict(w)


def nft_cancel(wid, uid=None):
    with _lock:
        w = _db.execute("SELECT * FROM nft_wd WHERE id=?", (wid,)).fetchone()
        if not w or w["status"] != "queued" or (uid is not None and w["uid"] != uid):
            return False
        _inv_add(w["uid"], w["item"], 1)
        _db.execute("UPDATE nft_wd SET status='cancel', done_ts=? WHERE id=?", (time.time(), wid))
        _db.commit()
        return True


def nft_queue(limit=50, status="queued"):
    with _lock:
        rows = _db.execute("SELECT w.*, u.name FROM nft_wd w LEFT JOIN users u ON u.id=w.uid WHERE w.status=? ORDER BY w.id LIMIT ?",
                           (status, limit)).fetchall()
        return [dict(r) for r in rows]


def nft_list(uid=None, limit=30):
    with _lock:
        if uid is None:
            rows = _db.execute("SELECT w.*, u.name FROM nft_wd w LEFT JOIN users u ON u.id=w.uid ORDER BY w.id DESC LIMIT ?", (limit,))
        else:
            rows = _db.execute("SELECT * FROM nft_wd WHERE uid=? ORDER BY id DESC LIMIT ?", (uid, limit))
        out = [dict(r) for r in rows.fetchall()]
        for r in out:
            if r["status"] == "queued":
                r["pos"] = _db.execute("SELECT COUNT(*) FROM nft_wd WHERE status='queued' AND id<=? AND item=?", (r["id"], r["item"])).fetchone()[0]
        return out


def nft_reset_stuck():
    """При старте: заявки, зависшие в sending (бот упал посреди перевода), не отправляем повторно автоматически,
    чтобы не выдать подарок дважды: статус review, админ решает (вернуть игроку предмет или считать выданным)."""
    with _lock:
        _db.execute("UPDATE nft_wd SET status='review', note='бот перезапускался во время перевода' WHERE status='sending'")
        _db.commit()


def nft_resolve(wid, delivered):
    """Админ разбирает заявку review: delivered=True считаем выданной, иначе предмет возвращается игроку."""
    with _lock:
        w = _db.execute("SELECT * FROM nft_wd WHERE id=?", (wid,)).fetchone()
        if not w or w["status"] != "review":
            return False
        if delivered:
            _db.execute("UPDATE nft_wd SET status='done', done_ts=? WHERE id=?", (time.time(), wid))
        else:
            _inv_add(w["uid"], w["item"], 1)
            _db.execute("UPDATE nft_wd SET status='fail', note='возвращено админом', done_ts=? WHERE id=?", (time.time(), wid))
        _db.commit()
        return True
