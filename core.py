import hashlib
import html
import json
import logging
import os
import re
import sqlite3
import time
import urllib.request

from telegram import InlineKeyboardButton as B
from telegram.constants import ParseMode
from telegram.error import BadRequest

import marketapp as ma

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
CARD = os.getenv("CARD_INFO", "Karta: 8600 0000 0000 0000")
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip()
DB_PATH = os.getenv("DB_PATH", "rent.db")
if WEBAPP_URL and not WEBAPP_URL.startswith("http"):
    WEBAPP_URL = "https://" + WEBAPP_URL

DISCOUNT_4PLUS_PERCENT = float(os.getenv("DISCOUNT_4PLUS_PERCENT", "10"))
MONTHLY_DISCOUNT_PERCENT = float(os.getenv("MONTHLY_DISCOUNT_PERCENT", "10"))
PROFIT_BUFFER_PERCENT = float(os.getenv("PROFIT_BUFFER_PERCENT", "3"))

# --- to'lov sozlamalari
TON_WALLET = os.getenv("TON_WALLET", "").strip()  # sizning TON hamyon manzilingiz
TONCENTER_KEY = os.getenv("TONCENTER_KEY", "").strip()  # ixtiyoriy (toncenter.com)
STAR_UZS = float(os.getenv("STAR_UZS", "300"))  # 1 Telegram Star = necha so'm
ORDER_TTL = int(os.getenv("ORDER_TTL_MIN", "120")) * 60  # to'lanmagan buyurtma umri

PAGE_SIZE = 5
HOME = [B("🏠 Menyu", callback_data="home")]
PAID_STATUSES = (
    "preparing", "waiting_wallet", "waiting_link", "active", "finished",
    "fulfilling", "done",
)

db = sqlite3.connect(DB_PATH, timeout=15, check_same_thread=False)
db.executescript(
    """
CREATE TABLE IF NOT EXISTS orders(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 user_id INT, nft TEXT, name TEXT,
 price REAL, base_price REAL DEFAULT 0,
 days INT, plan_type TEXT DEFAULT 'days',
 discount_pct REAL DEFAULT 0,
 status TEXT, ends INT,
 reminded INT DEFAULT 0, created INT DEFAULT 0
);
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, joined INT);
CREATE TABLE IF NOT EXISTS refs(user_id INTEGER PRIMARY KEY, ref INT);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
"""
)
db.commit()

for _col in (
    "method TEXT", "ton_amount REAL DEFAULT 0", "tx_hash TEXT",
    "kind TEXT DEFAULT 'rent'", "target TEXT", "promo TEXT",
    "stars INT DEFAULT 0", "paid_at INT DEFAULT 0",
):
    try:
        db.execute(f"ALTER TABLE orders ADD COLUMN {_col}")
    except sqlite3.OperationalError:
        pass
db.execute(
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_tx ON orders(tx_hash) WHERE tx_hash IS NOT NULL"
)
db.execute("CREATE TABLE IF NOT EXISTS promos(code TEXT PRIMARY KEY, pct REAL, uses INT)")
db.commit()


def get_setting(k, default=None):
    r = db.execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone()
    return r[0] if r else default


def set_setting(k, v):
    db.execute("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", (k, str(v)))
    db.commit()


def markup():
    try:
        return float(get_setting("markup", os.getenv("MARKUP_PERCENT", "15")))
    except ValueError:
        return 15.0


try:
    db.execute("ALTER TABLE users ADD COLUMN username TEXT")
    db.commit()
except sqlite3.OperationalError:
    pass


def add_user(uid, username=None):
    db.execute(
        "INSERT OR IGNORE INTO users(id,joined) VALUES(?,?)", (uid, int(time.time()))
    )
    if username:
        db.execute("UPDATE users SET username=? WHERE id=?", (username, uid))
    db.commit()


def move_status(oid, old, new):
    cur = db.execute(
        "UPDATE orders SET status=? WHERE id=? AND status=?", (new, oid, old)
    )
    db.commit()
    return cur.rowcount == 1


def user_completed_rentals(uid):
    ph = ",".join("?" * len(PAID_STATUSES))
    row = db.execute(
        f"SELECT COUNT(*) FROM orders WHERE user_id=? AND kind='rent' AND status IN ({ph})",
        (uid, *PAID_STATUSES),
    ).fetchone()
    return int(row[0]) if row else 0


# ------------------------------------------------ kurs va format

_RATE = {"v": 0.0, "ts": 0.0}


def rate():
    """1 TON = necha so'm (10 daqiqa keshlanadi)."""
    if _RATE["v"] and time.time() - _RATE["ts"] < 600:
        return _RATE["v"]
    try:
        url = (
            "https://api.coingecko.com/api/v3/simple/price"
            "?ids=the-open-network&vs_currencies=uzs"
        )
        with urllib.request.urlopen(url, timeout=5) as r:
            v = float(json.load(r)["the-open-network"]["uzs"])
        _RATE.update(v=v, ts=time.time())
        return v
    except Exception as e:
        logging.warning("Kurs olinmadi: %s", e)
        return _RATE["v"] or float(os.getenv("TON_UZS", "35000"))


def round_uzs(amount):
    return int(round(max(0.0, float(amount)), -2))


def uzs_to_ton(uzs):
    return float(uzs) / rate()


def uzs_fmt(amount):
    n = round_uzs(amount)
    return f"{n:,}".replace(",", " ") + " so'm"


def ton(x):
    return f"{x:.3f}".rstrip("0").rstrip(".") or "0"


def esc(s):
    return html.escape(str(s))


def short(addr):
    a = str(addr)
    return a if len(a) <= 12 else a[:6] + "..." + a[-4:]


# ------------------------------------------------ narx va muddat hisob-kitobi


def calc_rental_quote(gift, days, uid, plan_type="days", promo_pct=0.0):
    """
    Marketapp belgilagan bazaviy narx asosida ustama, muddat / oylik obuna
    va 4+ ijara chegirmasini hisoblaydi. Zarar kelmasligi uchun bazaviy
    xavfsiz narxdan pastga tushirmaydi.
    """
    days = max(1, int(days))
    m_pct = markup()
    r = rate()

    base_day_ton = float(gift.get("base_day", 0.0))
    base_day_uzs = base_day_ton * r
    per_day_uzs = base_day_uzs * (1.0 + m_pct / 100.0)

    if plan_type == "monthly" or days >= 30:
        days = 30
        plan_type = "monthly"
        gross_uzs = per_day_uzs * days * (1.0 - MONTHLY_DISCOUNT_PERCENT / 100.0)
    else:
        plan_type = "days"
        gross_uzs = per_day_uzs * days

    base_total_uzs = base_day_uzs * days
    min_safe_uzs = base_total_uzs * (1.0 + PROFIT_BUFFER_PERCENT / 100.0)
    gross_uzs = max(gross_uzs, min_safe_uzs)

    # 4 va undan ko'p arenda olgan foydalanuvchi uchun chegirma
    prev_rentals = user_completed_rentals(uid)
    discount_pct = DISCOUNT_4PLUS_PERCENT if prev_rentals >= 4 else 0.0

    if discount_pct > 0:
        discounted_uzs = gross_uzs * (1.0 - discount_pct / 100.0)
        final_uzs = round_uzs(max(discounted_uzs, min_safe_uzs))
        if final_uzs >= round_uzs(gross_uzs):
            discount_pct = 0.0
            final_uzs = round_uzs(gross_uzs)
    else:
        final_uzs = round_uzs(gross_uzs)

    # promokod chegirmasi (bazaviy xavfsiz narxdan pastga tushmaydi)
    applied_promo = 0.0
    if promo_pct > 0:
        after = round_uzs(max(final_uzs * (1.0 - promo_pct / 100.0), min_safe_uzs))
        if after < final_uzs:
            final_uzs = after
            applied_promo = promo_pct

    return {
        "promo_pct": applied_promo,
        "days": days,
        "plan_type": plan_type,
        "per_day_uzs": round_uzs(per_day_uzs),
        "gross_uzs": round_uzs(gross_uzs),
        "discount_pct": discount_pct,
        "price_uzs": float(final_uzs),
        "base_uzs": round_uzs(base_total_uzs),
        "prev_rentals": prev_rentals,
    }


def gift_durations(gift):
    base_days = max(1, int(gift.get("days", 1)))
    options = sorted({base_days, 1, 3, 7, 14})
    return [d for d in options if d <= 30]


# ------------------------------------------------ yordamchilar


def to_dict(o):
    if hasattr(o, "model_dump"):
        return to_dict(o.model_dump())
    if isinstance(o, dict):
        return {k: to_dict(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [to_dict(i) for i in o]
    return o


def deep_find(d, *keys):
    wanted = [k.lower().replace("_", "") for k in keys]
    for want in wanted:
        queue = [d]
        while queue:
            cur = queue.pop(0)
            if isinstance(cur, dict):
                for k, v in cur.items():
                    if (
                        k.lower().replace("_", "") == want
                        and v not in (None, "")
                        and not isinstance(v, (dict, list))
                    ):
                        return v
                queue.extend(cur.values())
            elif isinstance(cur, list):
                queue.extend(cur)
    return None


def to_num(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


def to_ton(v):
    n = to_num(v)
    return n / 1e9 if n >= 1e6 else n


def kind_of(name):
    n = name.strip()
    if n.startswith("@") or re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{3,31}", n):
        return "usernames"
    if n.startswith("+") or re.fullmatch(r"[\d\s]{6,}", n):
        return "numbers"
    return "gifts"


def parse_gift(item):
    addr = deep_find(item, "nft_address", "address")
    if not addr:
        return None
    raw_day = to_ton(
        deep_find(
            item,
            "price_per_day",
            "daily_price",
            "price_day",
            "rent_price_per_day",
            "rent_price",
            "day_price",
            "price",
        )
    )
    days = to_num(
        deep_find(
            item,
            "min_rent_days",
            "min_days",
            "min_duration",
            "min_rent_duration",
            "days",
            "duration_days",
        )
    )
    if days >= 3600:
        days = days / 86400
    days = int(days) or 1

    m_pct = markup()
    r = rate()
    base_day_uzs = raw_day * r
    per_day_uzs = base_day_uzs * (1.0 + m_pct / 100.0)
    price_uzs = round_uzs(per_day_uzs * days)

    img = deep_find(item, "image", "image_url", "photo", "preview", "thumbnail")
    if not (isinstance(img, str) and img.startswith("http")):
        img = None
    name = str(deep_find(item, "nft_name", "item_name", "name", "title") or "Gift")
    m = re.match(r"(.+?)\s*#(\d+)", name)
    if not img and m:
        slug = re.sub(r"[^a-z0-9]", "", m.group(1).lower())
        img = f"https://nft.fragment.com/gift/{slug}-{m.group(2)}.medium.jpg"

    return {
        "kind": kind_of(name),
        "gid": hashlib.md5(str(addr).encode()).hexdigest()[:10],
        "addr": str(addr),
        "name": str(
            deep_find(item, "nft_name", "item_name", "name", "title") or "Gift"
        ),
        "per_day_uzs": round_uzs(per_day_uzs),
        "base_day": round(raw_day, 4),
        "base_day_uzs": round_uzs(base_day_uzs),
        "base_uzs": round_uzs(base_day_uzs * days),
        "days": days,
        "price_uzs": float(price_uzs),
        "img": img,
    }


# ------------------------------------------------ katalog (O'ZGARTIRILGAN BO'LIM)

CAT = {"ts": 0.0, "items": {}, "sample": ""}


def _raw_items(data):
    d = to_dict(data)
    if isinstance(d, dict):
        d = d.get("items") or d.get("data") or d.get("gifts") or []
    if isinstance(d, dict):
        d = list(d.values())
    return [i for i in (d or []) if isinstance(i, dict)]


async def load_catalog(force=False):
    fresh = time.time() - CAT["ts"] < 300
    if CAT["items"] and fresh and not force:
        return CAT["items"]
    raw = _raw_items(await ma.gifts_for_rent())
    CAT["sample"] = str(raw[:1])[:3500]
    logging.info("SAMPLE: %s", CAT["sample"])

    items = {}
    skipped = 0
    for i in raw[:1000]:
        g = parse_gift(i)
        if g and g["price_uzs"] > 0:
            items[g["gid"]] = g
        else:
            skipped += 1
    kinds = {}
    for g in items.values():
        kinds[g["kind"]] = kinds.get(g["kind"], 0) + 1
    logging.info("Katalog: kelgan=%s, qabul=%s, tashlangan=%s, turlari=%s", len(raw), len(items), skipped, kinds)

    CAT["items"] = items
    CAT["ts"] = time.time()
    return items


def view_list(items, v):
    res = list(items.values())
    q = (v.get("q") or "").lower()
    if q:
        res = [g for g in res if q in g["name"].lower()]
    if v.get("max"):
        res = [g for g in res if g["price_uzs"] <= v["max"]]
    s = v.get("sort", "price_asc")
    if s == "price_desc":
        res.sort(key=lambda g: -g["price_uzs"])
    elif s == "name":
        res.sort(key=lambda g: g["name"].lower())
    else:
        res.sort(key=lambda g: g["price_uzs"])
    return res


# ------------------------------------------------ xabar yuborish


async def show(q, text, kb=None, photo=None):
    """Xabarni yangilaydi. Rasm bo'lsa yangi xabar yuboradi."""
    msg = q.message
    if not photo and not msg.photo:
        try:
            await q.edit_message_text(
                text, parse_mode=ParseMode.HTML, reply_markup=kb
            )
            return
        except BadRequest as e:
            if "not modified" in str(e).lower():
                return
    try:
        await msg.delete()
    except Exception:
        pass
    if photo:
        try:
            await msg.chat.send_photo(
                photo, caption=text, parse_mode=ParseMode.HTML, reply_markup=kb
            )
            return
        except Exception as e:
            logging.warning("Rasm yuborilmadi: %s", e)
    await msg.chat.send_message(text, parse_mode=ParseMode.HTML, reply_markup=kb)

