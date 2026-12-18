import re
import time

from core import calc_rental_quote, db, get_setting, round_uzs

# ------------------------------------------------ mahsulotlar (Stars / Premium)
# Narxlar so'mda. Admin /price buyrug'i bilan o'zgartiradi.
DEFAULTS = {
    "prem_3": ("premium", "Telegram Premium · 3 oy", 160000),
    "prem_6": ("premium", "Telegram Premium · 6 oy", 220000),
    "prem_12": ("premium", "Telegram Premium · 12 oy", 390000),
    "stars_50": ("stars", "50 ta Telegram Stars", 14000),
    "stars_100": ("stars", "100 ta Telegram Stars", 28000),
    "stars_250": ("stars", "250 ta Telegram Stars", 70000),
    "stars_500": ("stars", "500 ta Telegram Stars", 140000),
    "stars_1000": ("stars", "1000 ta Telegram Stars", 280000),
}


def _num(key, default):
    try:
        return float(get_setting(key, default))
    except (TypeError, ValueError):
        return float(default)


def product_price(pid):
    return int(_num(f"price_{pid}", DEFAULTS[pid][2]))


def product_cost(pid):
    # tannarx berilmasa narxning 92% i deb olinadi (foyda hisobi uchun)
    return int(_num(f"cost_{pid}", DEFAULTS[pid][2] * 0.92))


def products():
    return [
        {"id": pid, "type": t, "title": title, "price": product_price(pid)}
        for pid, (t, title, _) in DEFAULTS.items()
    ]


# ------------------------------------------------ promokod


def promo_pct(code):
    """Promokod foizi (yaroqsiz bo'lsa ValueError)."""
    code = (code or "").strip().upper()
    if not code:
        return 0.0, ""
    row = db.execute("SELECT pct, uses FROM promos WHERE code=?", (code,)).fetchone()
    if not row or row[1] <= 0:
        raise ValueError("Promokod topilmadi yoki tugagan")
    return float(row[0]), code


def consume_promo(code):
    if code:
        db.execute("UPDATE promos SET uses=uses-1 WHERE code=? AND uses>0", (code,))
        db.commit()


# ------------------------------------------------ buyurtma yaratish


def create_order(uid, g, days, promo=""):
    """Ijara buyurtmasi. Bir xil to'lanmagan buyurtma bo'lsa, yangilanadi."""
    pct, code = promo_pct(promo)
    quote = calc_rental_quote(g, days, uid, plan_type="days", promo_pct=pct)
    now = int(time.time())
    money = (quote["price_uzs"], quote["base_uzs"], quote["discount_pct"], code or None, now)
    row = db.execute(
        "SELECT id FROM orders WHERE user_id=? AND nft=? AND days=? AND plan_type=? "
        "AND kind='rent' AND status='waiting_payment'",
        (uid, g["addr"], quote["days"], quote["plan_type"]),
    ).fetchone()
    if row:
        oid = row[0]
        db.execute(
            "UPDATE orders SET price=?, base_price=?, discount_pct=?, promo=?, created=?, "
            "method=NULL, ton_amount=0, stars=0 WHERE id=?",
            (*money, oid),
        )
    else:
        oid = db.execute(
            "INSERT INTO orders(user_id,nft,days,plan_type,kind,name,status,"
            "price,base_price,discount_pct,promo,created) "
            "VALUES(?,?,?,?,'rent',?,'waiting_payment',?,?,?,?,?)",
            (uid, g["addr"], quote["days"], quote["plan_type"], g["name"], *money),
        ).lastrowid
    db.commit()
    return oid


def clean_target(t):
    t = (t or "").strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", t):
        raise ValueError("Telegram username noto'g'ri (masalan: @username)")
    return "@" + t


def create_shop_order(uid, pid, target, promo=""):
    if pid not in DEFAULTS:
        raise ValueError("Mahsulot topilmadi")
    target = clean_target(target)
    pct, code = promo_pct(promo)
    price = product_price(pid)
    cost = product_cost(pid)
    if pct > 0:
        price = int(max(round_uzs(price * (1 - pct / 100.0)), cost))
    title = DEFAULTS[pid][1]
    oid = db.execute(
        "INSERT INTO orders(user_id,nft,days,plan_type,kind,name,target,status,"
        "price,base_price,discount_pct,promo,created) "
        "VALUES(?,?,0,'shop','shop',?,?,'waiting_payment',?,?,0,?,?)",
        (uid, pid, title, target, price, cost, code or None, int(time.time())),
    ).lastrowid
    db.commit()
    return oid


# ------------------------------------------------ o'qish / ko'rinish

COLS = (
    "id,user_id,nft,name,price,base_price,days,plan_type,discount_pct,status,ends,"
    "kind,target,method,ton_amount,stars,promo,created"
)


def get_order(oid, uid=None):
    q = f"SELECT {COLS} FROM orders WHERE id=?"
    args = [oid]
    if uid is not None:
        q += " AND user_id=?"
        args.append(uid)
    r = db.execute(q, args).fetchone()
    return dict(zip(COLS.split(","), r)) if r else None


STATUS = {
    "waiting_payment": "⏳ To'lov kutilmoqda",
    "paid_check": "🔎 Chek tekshirilmoqda",
    "preparing": "⚙️ Tayyorlanmoqda",
    "waiting_wallet": "⚙️ Tayyorlanmoqda",
    "waiting_link": "🔗 Havola kutilmoqda",
    "active": "✅ Faol",
    "finished": "⌛ Tugagan",
    "fulfilling": "🛠 Bajarilmoqda",
    "done": "✅ Bajarildi",
    "cancelled": "❌ Bekor qilingan",
}


def order_api(o):
    return {
        "id": o["id"],
        "kind": o["kind"] or "rent",
        "name": o["name"],
        "days": o["days"],
        "plan": o["plan_type"],
        "price": o["price"],
        "discount": o["discount_pct"],
        "promo": o["promo"],
        "target": o["target"],
        "method": o["method"],
        "status": o["status"],
        "label": STATUS.get(o["status"], o["status"]),
        "ends": o["ends"],
    }
