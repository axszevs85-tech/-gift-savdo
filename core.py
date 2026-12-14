import hashlib
import html
import logging
import os
import sqlite3
import time

from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as M
from telegram.constants import ParseMode
from telegram.error import BadRequest

import marketapp as ma

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
CARD = os.getenv("CARD_INFO", "Karta: XXXX XXXX XXXX XXXX")
PAGE_SIZE = 5
HOME = [B("🏠 Menyu", callback_data="home")]

db = sqlite3.connect("rent.db", timeout=15, check_same_thread=False)
db.executescript(
    """
CREATE TABLE IF NOT EXISTS orders(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 user_id INT, nft TEXT, name TEXT, price REAL,
 days INT, status TEXT, ends INT,
 reminded INT DEFAULT 0, created INT DEFAULT 0
);
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, joined INT);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
"""
)
db.commit()


def get_setting(k, default=None):
    r = db.execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone()
    return r[0] if r else default


def set_setting(k, v):
    db.execute("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", (k, str(v)))
    db.commit()


def markup():
    try:
        return float(get_setting("markup", os.getenv("MARKUP_PERCENT", "10")))
    except ValueError:
        return 10.0


def add_user(uid):
    db.execute(
        "INSERT OR IGNORE INTO users(id,joined) VALUES(?,?)", (uid, int(time.time()))
    )
    db.commit()


def move_status(oid, old, new):
    cur = db.execute(
        "UPDATE orders SET status=? WHERE id=? AND status=?", (new, oid, old)
    )
    db.commit()
    return cur.rowcount == 1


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


def ton(x):
    return f"{x:.3f}".rstrip("0").rstrip(".") or "0"


def esc(s):
    return html.escape(str(s))


def parse_gift(item):
    addr = deep_find(item, "nft_address", "address")
    if not addr:
        return None
    raw_day = to_ton(
        deep_find(
            item, "price_per_day", "daily_price", "price_day", "rent_price_per_day"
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
    per_day = round(raw_day * (1 + markup() / 100), 3)
    img = deep_find(item, "image", "image_url", "photo", "preview", "thumbnail")
    if not (isinstance(img, str) and img.startswith("http")):
        img = None
    return {
        "gid": hashlib.md5(str(addr).encode()).hexdigest()[:10],
        "addr": str(addr),
        "name": str(
            deep_find(item, "nft_name", "item_name", "name", "title") or "Gift"
        ),
        "per_day": per_day,
        "base_day": round(raw_day, 3),
        "base": round(raw_day * days, 3),
        "days": days,
        "price": round(per_day * days, 3),
        "img": img,
                }
    # ------------------------------------------------ katalog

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
    for i in raw[:60]:
        g = parse_gift(i)
        if g and g["price"] > 0:
            items[g["gid"]] = g
    CAT["items"] = items
    CAT["ts"] = time.time()
    return items


def view_list(items, v):
    res = list(items.values())
    q = (v.get("q") or "").lower()
    if q:
        res = [g for g in res if q in g["name"].lower()]
    if v.get("max"):
        res = [g for g in res if g["price"] <= v["max"]]
    s = v.get("sort", "price_asc")
    if s == "price_desc":
        res.sort(key=lambda g: -g["price"])
    elif s == "name":
        res.sort(key=lambda g: g["name"].lower())
    else:
        res.sort(key=lambda g: g["price"])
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

# ------------------------------------------------ kurs va format

import json
import urllib.request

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
        return _RATE["v"] or float(os.getenv("TON_UZS", "30000"))


def uzs(t):
    """TON miqdorini so'mga o'tkazadi."""
    n = int(round(to_num(t) * rate(), -2))
    return f"{n:,}".replace(",", " ") + " so'm"


def money(t):
    """Masalan: 1.5 TON (~45 000 so'm)"""
    return f"{ton(to_num(t))} TON (~{uzs(t)})"


def short(addr):
    a = str(addr)
    return a if len(a) <= 12 else a[:6] + "..." + a[-4:]
