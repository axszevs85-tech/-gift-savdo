import json
import logging
import time
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as M, Update
from telegram.ext import ContextTypes
import marketapp as ma
from catalog import view
from core import (
    ADMIN_ID, CAT, CARD, HOME, WEBAPP_URL,
    calc_rental_quote, db, esc, move_status, show, uzs_fmt,
)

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
    rows = []
    if WEBAPP_URL:
        rows.append([B("🌐 Giftlarni sayt (Mini App)da ko'rish", web_app={"url": WEBAPP_URL})])
        rows.append([B("📋 Bot ichidagi ro'yxat", callback_data="l:0")])
    else:
        rows.append([B("🎁 Giftlarni ko'rish", callback_data="l:0")])
    rows.append([
        B("📦 Ijaralarim", callback_data="my"),
        B("❓ Qanday ishlaydi", callback_data="how"),
    ])
    rows.append([B("📄 Shartlar", callback_data="terms")])
    return M(rows)


async def buy(q, c, gid, days=None, plan_type="days"):
    g = CAT["items"].get(gid)
    if not g:
        return await show(
            q,
            "Katalog yangilangan. Qayta oching.",
            M([[B("🎁 Giftlar", callback_data="l:0")], HOME]),
        )
    uid = q.from_user.id
    chosen_days = int(days) if days else int(g["days"])
    quote = calc_rental_quote(g, chosen_days, uid, plan_type=plan_type)

    row = db.execute(
        "SELECT id FROM orders WHERE user_id=? AND nft=? AND days=? AND plan_type=? AND status='waiting_payment'",
        (uid, g["addr"], quote["days"], quote["plan_type"]),
    ).fetchone()
    if row:
        oid = row[0]
        db.execute(
            "UPDATE orders SET price=?, base_price=?, discount_pct=? WHERE id=?",
            (quote["price_uzs"], quote["base_uzs"], quote["discount_pct"], oid),
        )
        db.commit()
    else:
        cur = db.execute(
            """
            INSERT INTO orders(user_id,nft,name,price,base_price,days,plan_type,discount_pct,status,created)
            VALUES(?,?,?,?,?,?,?,?,?,?)
            """,
            (
                uid, g["addr"], g["name"], quote["price_uzs"], quote["base_uzs"],
                quote["days"], quote["plan_type"], quote["discount_pct"],
                "waiting_payment", int(time.time()),
            ),
        )
        db.commit()
        oid = cur.lastrowid

    plan_label = "🗓 Oylik obuna (30 kun)" if quote["plan_type"] == "monthly" else f"📅 {quote['days']} kun"
    text = (
        f"🧾 <b>Buyurtma #{oid}</b>\n\n"
        f"🎁 {esc(g['name'])}\n"
        f"{plan_label}\n"
    )
    if quote["discount_pct"] > 0:
        text += (
            f"🏷 Asl narx: <s>{uzs_fmt(quote['gross_uzs'])}</s>\n"
            f"🎉 Chegirma (4+ ijara): <b>-{quote['discount_pct']:g}%</b>\n"
        )
    text += (
        f"💰 To'lov summasi: <b>{uzs_fmt(quote['price_uzs'])}</b>\n\n"
        f"💳 Admin kartasiga (so'mda):\n<code>{esc(CARD)}</code>\n\n"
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
        "SELECT id,name,status,ends,plan_type,price FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10",
        (q.from_user.id,),
    ).fetchall()
    if not rows:
        return await show(
            q,
            "📦 <b>Ijaralarim</b>\n\nHozircha yo'q.",
            M([[B("🎁 Giftlar", callback_data="l:0")], HOME]),
        )
    lines = []
    for oid, name, status, ends, plan_type, price in rows:
        t_label = " · Oylik obuna" if plan_type == "monthly" else ""
        line = f"<b>#{oid}</b> {esc(name or 'Gift')}{t_label} · {uzs_fmt(price)}\n{STATUS.get(status, status)}"
        if ends and status == "active":
            t = time.strftime("%d.%m %H:%M", time.localtime(ends))
            line += f" · {t} gacha"
        lines.append(line)
    await show(q, "📦 <b>Ijaralarim</b>\n\n" + "\n\n".join(lines), M([HOME]))


async def receipt(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not u.message or not u.effective_user:
        return
    row = db.execute(
        "SELECT id,name,price,days,plan_type FROM orders WHERE user_id=? AND status='waiting_payment' ORDER BY id DESC",
        (u.effective_user.id,),
    ).fetchone()
    if not row:
        return
    oid, name, price, days, plan_type = row
    plan_txt = "Oylik obuna (30 kun)" if plan_type == "monthly" else f"{days} kun"
    await u.message.forward(ADMIN_ID)
    await c.bot.send_message(
        ADMIN_ID,
        f"🔔 <b>Yangi chek!</b>\n"
        f"🧾 Buyurtma #{oid}: <b>{esc(name)}</b>\n"
        f"📅 Muddat: {plan_txt}\n"
        f"💰 Summa: <b>{uzs_fmt(price)}</b>\n"
        f"👤 Foydalanuvchi ID: <code>{u.effective_user.id}</code>",
        parse_mode="HTML",
        reply_markup=M(
            [[
                B("✅ To'lov keldi", callback_data=f"ok:{oid}"),
                B("❌ Rad etish", callback_data=f"no:{oid}"),
            ]]
        ),
    )
    move_status(oid, "waiting_payment", "paid_check")
    await u.message.reply_text("📨 Chek qabul qilindi, admin tasdiqlashini kuting.")


async def on_webapp_data(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Mini App (sayt)dan yuborilgan gift tanlovini buyurtmaga aylantiradi."""
    if not u.message or not u.message.web_app_data or not u.effective_user:
        return
    raw = u.message.web_app_data.data or ""
    try:
        payload = json.loads(raw)
    except Exception:
        return
    gid = str(payload.get("gid") or "")
    days = int(payload.get("days") or 1)
    plan_type = "monthly" if payload.get("plan_type") == "monthly" or days >= 30 else "days"
    g = CAT["items"].get(gid)
    if not g:
        return await u.message.reply_text("⚠️ Gift topilmadi yoki katalog yangilandi. Qayta tanlang.")

    uid = u.effective_user.id
    quote = calc_rental_quote(g, days, uid, plan_type=plan_type)
    cur = db.execute(
        """
        INSERT INTO orders(user_id,nft,name,price,base_price,days,plan_type,discount_pct,status,created)
        VALUES(?,?,?,?,?,?,?,?,?,?)
        """,
        (
            uid, g["addr"], g["name"], quote["price_uzs"], quote["base_uzs"],
            quote["days"], quote["plan_type"], quote["discount_pct"],
            "waiting_payment", int(time.time()),
        ),
    )
    db.commit()
    oid = cur.lastrowid
    plan_label = "🗓 Oylik obuna (30 kun)" if quote["plan_type"] == "monthly" else f"📅 {quote['days']} kun"
    text = (
        f"🧾 <b>Buyurtma #{oid}</b> (Saytdan)\n\n"
        f"🎁 {esc(g['name'])}\n"
        f"{plan_label}\n"
    )
    if quote["discount_pct"] > 0:
        text += f"🎉 Chegirma (4+ ijara): <b>-{quote['discount_pct']:g}%</b>\n"
    text += (
        f"💰 To'lov summasi: <b>{uzs_fmt(quote['price_uzs'])}</b>\n\n"
        f"💳 Admin kartasiga (so'mda):\n<code>{esc(CARD)}</code>\n\n"
        "📸 To'lovdan so'ng <b>chek rasmini</b> yuboring."
    )
    await u.message.reply_text(
        text,
        parse_mode="HTML",
        reply_markup=M([[B("❌ Bekor qilish", callback_data=f"cancel:{oid}")], HOME]),
    )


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
        "SELECT id,user_id,name,ends,reminded,plan_type FROM orders WHERE status='active'"
    ).fetchall()
    for oid, uid, name, ends, reminded, plan_type in rows:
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
            user_text = f"⏰ Eslatma: <b>{esc(name)}</b> ijarasi tugashiga 24 soatdan kam vaqt qoldi!"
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
        
