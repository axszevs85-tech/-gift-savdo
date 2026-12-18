import logging
import time

import marketapp as ma
from core import ADMIN_ID, ORDER_TTL, db, esc
from pay import check_ton
from shop import STATUS  # noqa: F401  (web.py uchun)


async def connect_link(uid, oid, link):
    """Mijoz yuborgan fragment.com / TON Connect havolasi bilan giftni ulaydi."""
    link = (link or "").strip()
    if not any(x in link for x in ("fragment.com", "tc://", "ton-connect", "tonconnect")):
        raise ValueError("Bu fragment.com «Connect TON» havolasi emas")
    row = db.execute(
        "SELECT nft, days FROM orders "
        "WHERE id=? AND user_id=? AND kind='rent' AND status='waiting_link'",
        (oid, uid),
    ).fetchone()
    if not row:
        raise ValueError("Bu buyurtma havola kutmayapti")
    try:
        await ma.connect_tonconnect(row[0], link)
    except Exception as e:
        logging.exception(e)
        raise ValueError("Ulashda xato. Yangi havola yuboring.")
    ends = int(time.time()) + row[1] * 86400
    cur = db.execute(
        "UPDATE orders SET status='active', ends=?, reminded=0 "
        "WHERE id=? AND status='waiting_link'",
        (ends, oid),
    )
    db.commit()
    return ends


async def checker(c):
    """Soatlik ish: ijara tugashi, eslatma va eskirgan buyurtmalarni bekor qilish."""
    now = int(time.time())
    db.execute(
        "UPDATE orders SET status='cancelled' WHERE status='waiting_payment' AND created<?",
        (now - ORDER_TTL,),
    )
    db.commit()
    rows = db.execute(
        "SELECT id,user_id,name,ends,reminded FROM orders WHERE status='active'"
    ).fetchall()
    for oid, uid, name, ends, reminded in rows:
        if not ends:
            continue
        left = ends - now
        if left <= 0:
            db.execute("UPDATE orders SET status='finished' WHERE id=?", (oid,))
            db.commit()
            user_text = f"⌛ <b>{esc(name)}</b> ijarasi tugadi."
            admin_text = f"⌛ Buyurtma #{oid} ({esc(name)}) ijara muddati tugadi."
        elif left <= 86400 and not reminded:
            db.execute("UPDATE orders SET reminded=1 WHERE id=?", (oid,))
            db.commit()
            user_text = f"⏰ Eslatma: <b>{esc(name)}</b> ijarasi tugashiga 24 soatdan kam qoldi!"
            admin_text = None
        else:
            continue
        try:
            await c.bot.send_message(uid, user_text, parse_mode="HTML")
        except Exception as e:
            logging.warning("Yuborilmadi (%s): %s", uid, e)
        if admin_text:
            try:
                await c.bot.send_message(ADMIN_ID, admin_text, parse_mode="HTML")
            except Exception as e:
                logging.warning("Adminga xabar yuborilmadi: %s", e)


async def ton_job(c):
    try:
        await check_ton(c.bot, min_gap=10)
    except Exception as e:
        logging.warning("ton_job: %s", e)
        
