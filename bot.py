import logging
import time
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as M, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler,
    ContextTypes, MessageHandler, filters,
)
import marketapp as ma
from admin import admin_cb, admin_cmd, markup_cmd
from catalog import filter_menu, show_gift, show_list, sort_menu, SORTS, view
from core import (
    ADMIN_ID, BOT_TOKEN, CAT, CARD, HOME, add_user,
    db, esc, move_status, show, ton,
)

WELCOME = (
    "🎁 <b>Arenda Gift</b>\n\n"
    "Telegram giftlarini profilingizda ko'rsatish uchun ijaraga oling.\n\n"
    "⚡ Tez   🔒 Xavfsiz   💎 TON"
)
HOW = (
    "❓ <b>Qanday ishlaydi?</b>\n\n"
    "1️⃣ Giftni tanlang\n"
    "2️⃣ To'lov qilib, chek rasmini yuboring\n"
    "3️⃣ Admin to'lovni tasdiqlaydi\n"
    "4️⃣ fragment.com «Connect TON» havolasini yuborasiz\n"
    "5️⃣ Gift profilingizda ko'rinadi\n"
    "6️⃣ Muddat tugagach ulanish uziladi\n\n"
    "<i>Ijara NFTga egalik huquqini bermaydi.</i>"
)
TERMS = (
    "📄 <b>Shartlar</b>\n\n"
    "• Ijara faqat profilda ko'rsatish uchun.\n"
    "• NFT xizmat hamyonida qoladi.\n"
    "• Tasdiqlangan to'lov qaytarilmaydi.\n"
    "• Bot parol yoki seed phrase so'ramaydi.\n"
    "• Muddat tugagach ulanish uziladi."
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


async def start(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if u.message and u.effective_user:
        add_user(u.effective_user.id)
        await u.message.reply_text(WELCOME, parse_mode=ParseMode.HTML, reply_markup=menu())


async def my_id(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if u.message and u.effective_user:
        await u.message.reply_text(f"Telegram ID: {u.effective_user.id}")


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
    await show(q, text, M([[B("❌ Bekor qilish", callback_data=f"cancel:{oid}")], HOME]))


async def cancel_order(q, oid):
    cur = db.execute(
        "UPDATE orders SET status='cancelled' WHERE id=? AND user_id=? AND status='waiting_payment'",
        (oid, q.from_user.id),
    )
    db.commit()
    text = f"❌ Buyurtma #{oid} bekor qilindi." if cur.rowcount else "Bekor qilib bo'lmaydi."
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
            line += f" · {time.strftime('%d.%m %H:%M', time.localtime(ends))} gacha"
        lines.append(line)
    await show(q, "📦 <b>Ijaralarim</b>\n\n" + "\n\n".join(lines), M([HOME]))


async def buttons(u: Update, c: ContextTypes.DEFAULT_TYPE):
    q = u.callback_query
    if not q:
        return
    await q.answer()
    d = q.data or ""
    c.user_data.pop("await", None)
    is_admin = q.from_user.id == ADMIN_ID
    try:
        if d == "home":
            await show(q, WELCOME, menu())
        elif d == "how":
            await show(q, HOW, M([HOME]))
        elif d == "terms":
            await show(q, TERMS, M([HOME]))
        elif d == "my":
            await show_my(q)
        elif d == "noop":
            return
        elif d == "refresh":
            await show_list(q, c, 0, force=True)
        elif d.startswith("l:"):
            await show_list(q, c, int(d[2:]))
        elif d.startswith("g:"):
            await show_gift(q, c, d[2:])
        elif d.startswith("b:"):
            await buy(q, c, d[2:])
        elif d.startswith("cancel:"):
            await cancel_order(q, int(d[7:]))
        elif d == "srch":
            c.user_data["await"] = "search"
            await show(
                q,
                "🔍 Gift nomini yozing:",
                M([[B("❌ Bekor", callback_data="l:0")]]),
            )
        elif d == "fm":
            await filter_menu(q)
        elif d.startswith("f:"):
            view(c)["max"] = float(d[2:]) or None
            await show_list(q, c, 0)
        elif d == "sm":
            await sort_menu(q)
        elif d.startswith("s:") and d[2:] in SORTS:
            view(c)["sort"] = d[2:]
            await show_list(q, c, 0)
        elif d == "rs":
            c.user_data["v"] = {"sort": "price_asc", "max": None, "q": None}
            await show_list(q, c, 0)
        elif is_admin and d.startswith(("a:", "ok:", "no:", "paid:")):
            await admin_cb(q, c, d)
    except ValueError:
        await q.message.reply_text("Noto'g'ri tanlov.")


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
    db.execute("UPDATE orders SET status='active', ends=?, reminded=0 WHERE id=?", (ends, row[0]))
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


async def on_error(u, c: ContextTypes.DEFAULT_TYPE):
    logging.error("Xato: %s", c.error)


def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("id", my_id))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CommandHandler("markup", markup_cmd))
    app.add_handler(CallbackQueryHandler(buttons))
    app.add_handler(MessageHandler(filters.PHOTO, receipt))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_error_handler(on_error)
    if app.job_queue:
        app.job_queue.run_repeating(checker, interval=3600, first=30)
    app.run_polling()


if __name__ == "__main__":
    main()
