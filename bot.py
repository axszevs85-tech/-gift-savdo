import logging
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as M, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler,
    ContextTypes, MessageHandler, filters,
)
from admin import admin_cb, admin_cmd, markup_cmd
from catalog import filter_menu, show_bot_list, show_gift, show_list, sort_menu, SORTS, view
from core import ADMIN_ID, BOT_TOKEN, HOME, add_user, db, show
from flow import (
    buy, cancel_order, checker, menu, on_text, receipt, show_my, sig,
)
from web import start_web

WELCOME = (
    "🎁 <b>Arenda Gift</b>\n\n"
    "Telegram giftlarini sayt (Mini App) orqali tanlang, muddat yoki oylik obuna oling va profilingizda ko'rsating.\n\n"
    "⚡ Tez   🔒 Xavfsiz   💵 So'mda   🎉 4+ ijaraga chegirma"
)
HOW = (
    "❓ <b>Qanday ishlaydi?</b>\n\n"
    "1️⃣ Sayt (Mini App) yoki katalogdan giftni va muddat/oylik obunani tanlang\n"
    "2️⃣ Admin kartasiga so'mda to'lov qilib, chek rasmini yuboring\n"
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
    "• 4 va undan ko'p ijarada chegirma amal qiladi.\n"
    "• Tasdiqlangan to'lov qaytarilmaydi.\n"
    "• Bot parol yoki seed phrase so'ramaydi.\n"
    "• Muddat tugagach ulanish uziladi."
)


async def start(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if u.message and u.effective_user:
        uid = u.effective_user.id
        new = not db.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone()
        ref = c.args[0][4:] if c.args and c.args[0].startswith("ref_") else ""
        if new and ref.isdigit() and int(ref) != uid:
            db.execute("INSERT OR IGNORE INTO refs(user_id,ref) VALUES(?,?)", (uid, int(ref)))
        add_user(uid, u.effective_user.username)
        await u.message.reply_text(
            WELCOME, parse_mode=ParseMode.HTML, reply_markup=menu()
        )


async def my_id(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if u.message and u.effective_user:
        await u.message.reply_text(f"Telegram ID: {u.effective_user.id}")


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
        elif d.startswith("l:bot:"):
            await show_bot_list(q, c, int(d[6:]))
        elif d.startswith("l:"):
            await show_list(q, c, int(d[2:]))
        elif d.startswith("g:"):
            await show_gift(q, c, d[2:])
        elif d.startswith("b:"):
            parts = d[2:].split(":")
            gid = parts[0]
            days = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None
            plan_type = parts[2] if len(parts) > 2 else "days"
            await buy(q, c, gid, days=days, plan_type=plan_type)
        elif d.startswith("cancel:"):
            await cancel_order(q, int(d[7:]))
        elif d == "srch":
            c.user_data["await"] = "search"
            await show(
                q,
                "🔍 Gift nomini yozing:",
                M([[B("❌ Bekor", callback_data="l:bot:0")]]),
            )
        elif d == "fm":
            await filter_menu(q)
        elif d.startswith("f:"):
            view(c)["max"] = float(d[2:]) or None
            await show_bot_list(q, c, 0)
        elif d == "sm":
            await sort_menu(q)
        elif d.startswith("s:") and d[2:] in SORTS:
            view(c)["sort"] = d[2:]
            await show_bot_list(q, c, 0)
        elif d == "rs":
            c.user_data["v"] = {"sort": "price_asc", "max": None, "q": None}
            await show_bot_list(q, c, 0)
        elif is_admin and d.startswith(("a:", "ok:", "no:", "paid:")):
            await admin_cb(q, c, d)
    except ValueError:
        await q.message.reply_text("Noto'g'ri tanlov.")


async def on_error(u, c: ContextTypes.DEFAULT_TYPE):
    logging.error("Xato: %s", c.error)


def main():
    app = Application.builder().token(BOT_TOKEN).post_init(start_web).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("id", my_id))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CommandHandler("markup", markup_cmd))
    app.add_handler(CommandHandler("sig", sig))
    app.add_handler(CallbackQueryHandler(buttons))
    app.add_handler(MessageHandler(filters.PHOTO, receipt))
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, on_text)
    )
    app.add_error_handler(on_error)
    if app.job_queue:
        app.job_queue.run_repeating(checker, interval=3600, first=30)
    app.run_polling()


if __name__ == "__main__":
    main()

