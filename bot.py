import logging
from telegram import (
    InlineKeyboardButton as B, InlineKeyboardMarkup as M,
    MenuButtonWebApp, Update, WebAppInfo,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, ContextTypes,
    MessageHandler, PreCheckoutQueryHandler, filters,
)
from admin import admin_cb, admin_cmd, markup_cmd, price_cmd, promo_cmd, sig
from core import ADMIN_ID, BOT_TOKEN, WEBAPP_URL, add_user, db
from flow import checker, ton_job
from pay import mark_paid
from shop import get_order
from web import start_web

WELCOME = (
    "🎁 <b>Arenda Gift</b>\n\n"
    "Telegram giftlarini ijaraga oling, Stars va Premium xarid qiling — "
    "hammasi Mini App ichida.\n\n"
    "💎 TON   💳 Karta   ⭐ Stars   ⚡ Avtomatik tasdiqlash\n"
    "🎉 4+ ijaraga chegirma"
)


def open_kb():
    if not WEBAPP_URL:
        return None
    return M([[B("🎁 Mini App'ni ochish", web_app=WebAppInfo(url=WEBAPP_URL))]])


async def start(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not (u.message and u.effective_user):
        return
    uid = u.effective_user.id
    new = not db.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone()
    ref = c.args[0][4:] if c.args and c.args[0].startswith("ref_") else ""
    if new and ref.isdigit() and int(ref) != uid:
        db.execute("INSERT OR IGNORE INTO refs(user_id,ref) VALUES(?,?)", (uid, int(ref)))
    add_user(uid, u.effective_user.username)
    if not WEBAPP_URL:
        return await u.message.reply_text("⚠️ WEBAPP_URL sozlanmagan (admin bilan bog'laning).")
    await u.message.reply_text(WELCOME, parse_mode=ParseMode.HTML, reply_markup=open_kb())


async def my_id(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if u.message and u.effective_user:
        await u.message.reply_text(f"Telegram ID: {u.effective_user.id}")


async def anything(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Boshqa har qanday xabarga: Mini App'ga yo'naltiradi."""
    if u.message and u.effective_user and u.effective_user.id != ADMIN_ID:
        await u.message.reply_text(
            "Hamma amallar Mini App ichida 👇", reply_markup=open_kb()
        )


async def admin_buttons(u: Update, c: ContextTypes.DEFAULT_TYPE):
    q = u.callback_query
    if not q:
        return
    await q.answer()
    if q.from_user.id != ADMIN_ID:
        return
    d = q.data or ""
    try:
        await admin_cb(q, c, d)
        if d.startswith(("ok:", "no:", "paid:", "done:")):
            try:
                await q.edit_message_reply_markup(None)
            except Exception:
                pass
    except ValueError:
        await q.message.reply_text("Noto'g'ri tanlov.")


# ------------------------------------------------ Telegram Stars


async def pre_checkout(u: Update, c: ContextTypes.DEFAULT_TYPE):
    q = u.pre_checkout_query
    ok, err = False, "Buyurtma topilmadi"
    try:
        oid = int(q.invoice_payload.split(":")[1])
        o = get_order(oid, q.from_user.id)
        if o and o["status"] == "waiting_payment" and o["stars"] == q.total_amount:
            ok, err = True, None
        elif o:
            err = "Buyurtma allaqachon to'langan yoki bekor qilingan"
    except Exception as e:
        logging.warning("pre_checkout: %s", e)
    await q.answer(ok=ok, error_message=err)


async def stars_paid(u: Update, c: ContextTypes.DEFAULT_TYPE):
    sp = u.message.successful_payment
    try:
        oid = int(sp.invoice_payload.split(":")[1])
    except Exception:
        return
    await mark_paid(c.bot, oid, "stars", ref=sp.telegram_payment_charge_id)


# ------------------------------------------------ ishga tushirish


async def post_init(app: Application):
    await start_web(app)
    if WEBAPP_URL:
        try:
            await app.bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(text="🎁 Ochish", web_app=WebAppInfo(url=WEBAPP_URL))
            )
        except Exception as e:
            logging.warning("Menu tugmasi o'rnatilmadi: %s", e)


async def on_error(u, c: ContextTypes.DEFAULT_TYPE):
    logging.error("Xato: %s", c.error)


def main():
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("id", my_id))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CommandHandler("markup", markup_cmd))
    app.add_handler(CommandHandler("promo", promo_cmd))
    app.add_handler(CommandHandler("price", price_cmd))
    app.add_handler(CommandHandler("sig", sig))
    app.add_handler(PreCheckoutQueryHandler(pre_checkout))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, stars_paid))
    app.add_handler(CallbackQueryHandler(admin_buttons))
    app.add_handler(MessageHandler(~filters.COMMAND, anything))
    app.add_error_handler(on_error)
    if app.job_queue:
        app.job_queue.run_repeating(checker, interval=600, first=30)
        app.job_queue.run_repeating(ton_job, interval=20, first=15)
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
    
