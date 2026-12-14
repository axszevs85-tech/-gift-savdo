import inspect
import logging
import time
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as M, Update
from telegram.ext import ContextTypes
from MarketappAPI import MarketappClient as MC
import marketapp as ma
from catalog import view
from core import ADMIN_ID, CAT, CARD, HOME, db, esc, money, move_status, show, ton

STATUS = {
    "waiting_payment": "⏳ To'lov kutilmoqda",
    "paid_check": "🔎 Tekshirilmoqda",
    "preparing": "🔎 Tekshirilmoqda",
    "waiting_wallet": "🔎 Tekshirilmoqda",
    "waiting_link": "🔗 Havola kutilmoqda",
    "active": "✅ Faol",
    "finished": "⌛ Tugagan",
    "cancelled": "❌ Bekor qilingan",
}


def menu():
    return M(
        [
            [B("🎁 Giftlarni ko'rish", callback_data="l:0")],
            [
                B("📦 Ijaralarim", callback_data="my"),
                B("❓ Qanday ishlaydi", callback_data="how"),
            ],
            [B("📄 Shartlar", callback_data="terms")],
        ]
    )


async def buy(q, c, gid):
    g = CAT["items"].get(gid)
    if not g:
        return await show(
            q,
            "Katalog yangilangan. Qayta oching.",
            M([[B("🎁 Giftlar", callback_data="l:0")], HOME]),
        )
    row = db.execute(
        "SELECT id FROM orders WHERE user_id=? AND nft=? AND status='waiting_payment'",
        (q.from_user.id, g["addr"]),
    ).fetchone()
    if row:
        oid = row[0]
    else:
        cur = db.execute(
            "INSERT INTO orders(user_id,nft,name,price,days,status,created) VALUES(?,?,?,?,?,?,?)",
            (q.from_user.id, g["addr"], g["name"], g["price"], g["days"],
             "waiting_payment", int(time.time())),
        )
        db.commit()
        oid = cur.lastrowid
    text = (
        f"🧾 <b>Buyurtma #{oid}</b>\n\n"
        f"🎁 {esc(g['name'])}\n"
        f"📅 {g['days']} kun\n"
        f"💰 <b>{ton(g['price'])} TON</b>\n\n"
        f"💳 To'lov:\n<code>{esc(CARD)}</code>\n\n"
        "📸 To'lovdan so'ng <b>chek rasmini</b> yuboring."
    )
    await show(
        q, text, M([[B("❌ Bekor qilish", callback_data=f"cancel:{oid}")], HOME])
    )


async def cancel_order(q, oid):
    cur = db.execute(
        "UPDATE orders SET status='cancelled' WHERE id=? AND user_id=? AND status='waiting_payment'",
        (oid, q.from_user.id),
    )
    db.commit()
    text = (
        f"❌ Buyurtma #{oid} bekor qilindi."
        if cur.rowcount
        else "Bekor qilib bo'lmaydi."
    )
    await show(q, text, M([[B("🎁 Giftlar", callback_data="l:0")], HOME]))


async def show_my(q):
    rows = db.execute(
        "SELECT id,name,status,ends FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10",
        (q.from_user.id,),
    ).fetchall()
    if not rows:
        return await show(
            q,
            "📦 <b>Ijaralarim</b>\n\nHozircha yo'q.",
            M([[B("🎁 Giftlar", callback_data="l:0")], HOME]),
        )
    lines = []
    for oid, name, status, ends in rows:
        line = f"<b>#{oid}</b> {esc(name or 'Gift')}\n{STATUS.get(status, status)}"
        if ends and status == "active":
            t = time.strftime("%d.%m %H:%M", time.localtime(ends))
            line += f" · {t} gacha"
        lines.append(line)
    await show(q, "📦 <b>Ijaralarim</b>\n\n" + "\n\n".join(lines), M([HOME]))


async def receipt(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not u.message or not u.effective_user:
        return
    row = db.execute(
        "SELECT id,name,price FROM orders WHERE user_id=? AND status='waiting_payment' ORDER BY id DESC",
        (u.effective_user.id,),
    ).fetchone()
    if not row:
        return
    await u.message.forward(ADMIN_ID)
    await c.bot.send_message(
        ADMIN_ID,
        f"🧾 Buyurtma #{row[0]}: {row[1]} — {ton(row[2])} TON",
        reply_markup=M(
            [[
                B("✅ To'lov keldi", callback_data=f"ok:{row[0]}"),
                B("❌ Rad etish", callback_data=f"no:{row[0]}"),
            ]]
        ),
    )
    move_status(row[0], "waiting_payment", "paid_check")
    await u.message.reply_text("📨 Chek qabul qilindi, admin tasdiqlashini kuting.")


async def on_text(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not u.message or not u.effective_user:
        return
    t = (u.message.text or "").strip()
    if c.user_data.pop("await", None) == "search":
        view(c)["q"] = t[:40]
        return await u.message.reply_text(
            f"🔍 «{t[:40]}» bo'yicha qidiruv tayyor.",
            reply_markup=M([[B("🎁 Natijalarni ko'rish", callback_data="l:0")]]),
        )
    if not any(x in t for x in ("fragment.com", "tc://", "ton-connect")):
        return
    row = db.execute(
        "SELECT id,nft,days FROM orders WHERE user_id=? AND status='waiting_link' ORDER BY id DESC",
        (u.effective_user.id,),
    ).fetchone()
    if not row:
        return
    try:
        await ma.connect_tonconnect(row[1], t)
    except Exception as e:
        logging.exception(e)
        return await u.message.reply_text("⚠️ Ulashda xato. Yangi havola yuboring.")
    ends = int(time.time()) + row[2] * 86400
    db.execute(
        "UPDATE orders SET status='active', ends=?, reminded=0 WHERE id=?",
        (ends, row[0]),
    )
    db.commit()
    await u.message.reply_text(
        "🎉 Gift profilingizga ulandi! «📦 Ijaralarim»da vaqtni ko'rasiz.",
        reply_markup=menu(),
    )


async def checker(c: ContextTypes.DEFAULT_TYPE):
    now = int(time.time())
    rows = db.execute(
        "SELECT id,user_id,name,ends,reminded FROM orders WHERE status='active'"
    ).fetchall()
    for oid, uid, name, ends, reminded in rows:
        if not ends:
            continue
        left = ends - now
        if left <= 0:
            db.execute("UPDATE orders SET status='finished' WHERE id=?", (oid,))
            text = f"⌛ {name} ijarasi tugadi."
        elif left <= 86400 and not reminded:
            db.execute("UPDATE orders SET reminded=1 WHERE id=?", (oid,))
            text = f"⏰ {name} ijarasi 24 soatdan kam qoldi."
        else:
            continue
        db.commit()
        try:
            await c.bot.send_message(uid, text)
        except Exception as e:
            logging.warning("Yuborilmadi (%s): %s", uid, e)


async def sig(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Vaqtinchalik: texnik ma'lumot yuboradi."""
    if not u.effective_user or u.effective_user.id != ADMIN_ID:
        return
    from MarketappAPI.types import models as m

    out = []
    for n in dir(m):
        cls = getattr(m, n)
        if ("Rent" in n or "TonConnect" in n) and hasattr(cls, "model_fields"):
            f = ", ".join(f"{k}: {v.annotation}" for k, v in cls.model_fields.items())
            out.append(f"{n}: {f}")
    await u.message.reply_text(("\n\n".join(out) or "topilmadi")[:3500])
