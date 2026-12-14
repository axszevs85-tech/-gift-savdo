import logging
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as M
from telegram.constants import ParseMode
import marketapp as ma
from core import (
    ADMIN_ID, CAT, HOME, db, esc, markup, move_status, set_setting, show, ton,
)

PAID = ("preparing", "waiting_wallet", "waiting_link", "active", "finished")


def panel_kb():
    return M(
        [
            [
                B("📊 Statistika", callback_data="a:stats"),
                B("🧾 Buyurtmalar", callback_data="a:orders"),
            ],
            [B("💹 Ustama foizi", callback_data="a:markup")],
            HOME,
        ]
    )


async def admin_cmd(u, c):
    if u.effective_user and u.effective_user.id == ADMIN_ID and u.message:
        await u.message.reply_text(
            "🛠 <b>Admin panel</b>", parse_mode=ParseMode.HTML, reply_markup=panel_kb()
        )


async def markup_cmd(u, c):
    if not u.effective_user or u.effective_user.id != ADMIN_ID or not u.message:
        return
    try:
        v = float(c.args[0].replace(",", "."))
        if not 0 <= v <= 300:
            raise ValueError
    except (IndexError, ValueError):
        return await u.message.reply_text("Namuna: /markup 15")
    set_setting("markup", v)
    CAT["ts"] = 0
    await u.message.reply_text(f"✅ Ustama foizi: {v:g}%")


async def approve(oid, c):
    if not move_status(oid, "paid_check", "preparing"):
        return await c.bot.send_message(ADMIN_ID, f"#{oid} allaqachon ko'rib chiqilgan.")
    nft = db.execute("SELECT nft FROM orders WHERE id=?", (oid,)).fetchone()[0]
    try:
        tx = await ma.pay_tx(nft)
    except Exception as e:
        logging.exception(e)
        move_status(oid, "preparing", "paid_check")
        return await c.bot.send_message(ADMIN_ID, f"#{oid} tranzaksiya xatosi: {e}")
    move_status(oid, "preparing", "waiting_wallet")
    body = str(tx)[:3000] if tx else "Avtomatik tranzaksiya yo'q. Marketapp'da qo'lda ijaraga oling."
    await c.bot.send_message(
        ADMIN_ID,
        f"#{oid} uchun:\n{body}",
        reply_markup=M([[B("💎 Hamyonda to'ladim", callback_data=f"paid:{oid}")]]),
    )


async def reject(oid, c):
    if not move_status(oid, "paid_check", "waiting_payment"):
        return await c.bot.send_message(ADMIN_ID, f"#{oid} allaqachon ko'rib chiqilgan.")
    uid = db.execute("SELECT user_id FROM orders WHERE id=?", (oid,)).fetchone()[0]
    await c.bot.send_message(
        uid, f"❌ Buyurtma #{oid}: chek tasdiqlanmadi. To'g'ri chekni qayta yuboring."
    )
    await c.bot.send_message(ADMIN_ID, f"#{oid} rad etildi.")


async def wallet_paid(oid, c):
    if not move_status(oid, "waiting_wallet", "waiting_link"):
        return await c.bot.send_message(ADMIN_ID, f"#{oid} allaqachon ko'rib chiqilgan.")
    uid = db.execute("SELECT user_id FROM orders WHERE id=?", (oid,)).fetchone()[0]
    await c.bot.send_message(
        uid,
        "✅ <b>To'lov tasdiqlandi.</b>\n\nfragment.com → «Connect TON» havolasini yuboring.",
        parse_mode=ParseMode.HTML,
    )


async def admin_cb(q, c, d):
    if d == "a:panel":
        await show(q, "🛠 <b>Admin panel</b>", panel_kb())
    elif d == "a:stats":
        users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        total = db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        ph = ",".join("?" * len(PAID))
        n, s = db.execute(
            f"SELECT COUNT(*), COALESCE(SUM(price),0) FROM orders WHERE status IN ({ph})",
            PAID,
        ).fetchone()
        act = db.execute("SELECT COUNT(*) FROM orders WHERE status='active'").fetchone()[0]
        await show(
            q,
            "📊 <b>Statistika</b>\n\n"
            f"👥 Foydalanuvchilar: <b>{users}</b>\n"
            f"🧾 Buyurtmalar: <b>{total}</b>\n"
            f"💰 To'langanlar: <b>{n}</b> ta · <b>{ton(s)} TON</b>\n"
            f"✅ Faol ijaralar: <b>{act}</b>",
            M([[B("⬅️ Panel", callback_data="a:panel")]]),
        )
    elif d == "a:orders":
        rows = db.execute(
            "SELECT id,name,price,status FROM orders ORDER BY id DESC LIMIT 10"
        ).fetchall()
        lines = [f"<b>#{i}</b> {esc(n)} · {ton(p)} TON · {s}" for i, n, p, s in rows]
        await show(
            q,
            "🧾 <b>Oxirgi buyurtmalar</b>\n\n" + ("\n".join(lines) or "Hozircha yo'q."),
            M([[B("⬅️ Panel", callback_data="a:panel")]]),
        )
    elif d == "a:markup":
        await show(
            q,
            f"💹 Joriy ustama: <b>{markup():g}%</b>\n\nO'zgartirish: <code>/markup 15</code>",
            M([[B("⬅️ Panel", callback_data="a:panel")]]),
        )
    elif d.startswith("ok:"):
        await approve(int(d[3:]), c)
    elif d.startswith("no:"):
        await reject(int(d[3:]), c)
    elif d.startswith("paid:"):
        await wallet_paid(int(d[5:]), c)
