import time
import logging
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as M
from telegram.constants import ParseMode
import marketapp as ma
from core import (
    ADMIN_ID, CAT, HOME, PAID_STATUSES,
    db, esc, markup, move_status, set_setting, show, uzs_fmt,
)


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
    row = db.execute("SELECT nft, user_id, name FROM orders WHERE id=?", (oid,)).fetchone()
    nft, uid, name = row[0], row[1], row[2]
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
    try:
        await c.bot.send_message(
            uid,
            f"✅ <b>#{oid} ({esc(name)}) uchun to'lovingiz qabul qilindi!</b>\n"
            "Tayyorlov jarayoni boshlandi, tez orada ulanish havolasi yuboriladi.",
            parse_mode=ParseMode.HTML,
        )
    except Exception as e:
        logging.warning("Foydalanuvchiga xabar bormadi: %s", e)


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
        ph = ",".join("?" * len(PAID_STATUSES))
        n, s, b = db.execute(
            f"SELECT COUNT(*), COALESCE(SUM(price),0), COALESCE(SUM(base_price),0) FROM orders WHERE status IN ({ph})",
            PAID_STATUSES,
        ).fetchone()
        act = db.execute("SELECT COUNT(*) FROM orders WHERE status='active'").fetchone()[0]
        monthly_n = db.execute(
            f"SELECT COUNT(*) FROM orders WHERE status IN ({ph}) AND plan_type='monthly'",
            PAID_STATUSES,
        ).fetchone()[0]
        disc_n = db.execute(
            f"SELECT COUNT(*) FROM orders WHERE status IN ({ph}) AND discount_pct > 0",
            PAID_STATUSES,
        ).fetchone()[0]
        net_profit = max(0.0, float(s) - float(b))

        def period(since):
            rs, rb, rn = db.execute(
                f"SELECT COALESCE(SUM(price),0), COALESCE(SUM(base_price),0), COUNT(*) "
                f"FROM orders WHERE status IN ({ph}) AND created>=?",
                (*PAID_STATUSES, since),
            ).fetchone()
            return rn, max(0.0, float(rs) - float(rb))

        now = int(time.time())
        day0 = (now + 18000) // 86400 * 86400 - 18000  # Toshkent vaqti bilan bugun 00:00
        t_n, t_p = period(day0)
        w_n, w_p = period(now - 7 * 86400)
        m_n, m_p = period(now - 30 * 86400)
        run = db.execute(
            "SELECT COALESCE(SUM((price-base_price)*1.0/MAX(days,1)),0) FROM orders WHERE status='active'"
        ).fetchone()[0]
        run = max(0.0, float(run))
        await show(
            q,
            "📊 <b>Statistika</b>\n\n"
            f"👥 Foydalanuvchilar: <b>{users}</b>\n"
            f"🧾 Buyurtmalar: <b>{total}</b>\n"
            f"💰 To'langanlar: <b>{n}</b> ta · <b>{uzs_fmt(s)}</b>\n"
            f"📈 Taxminiy foyda: <b>{uzs_fmt(net_profit)}</b>\n"
            f"\n💵 <b>Foyda</b>\n"
            f"Bugun: <b>{uzs_fmt(t_p)}</b> ({t_n} ta)\n"
            f"7 kun: <b>{uzs_fmt(w_p)}</b> ({w_n} ta)\n"
            f"30 kun: <b>{uzs_fmt(m_p)}</b> ({m_n} ta)\n"
            f"Faol ijaralardan kuniga: <b>{uzs_fmt(run)}</b>\n"
            f"Faol ijaralardan oyiga: <b>{uzs_fmt(run * 30)}</b>\n\n"
            f"✅ Faol ijaralar: <b>{act}</b>\n"
            f"🗓 Oylik obunalar: <b>{monthly_n}</b> ta\n"
            f"🎉 4+ chegirmali: <b>{disc_n}</b> ta",
            M([[B("⬅️ Panel", callback_data="a:panel")]]),
        )
    elif d == "a:orders":
        rows = db.execute(
            "SELECT o.id,o.name,o.price,o.status,o.plan_type,u.username FROM orders o LEFT JOIN users u ON u.id=o.user_id ORDER BY o.id DESC LIMIT 10"
        ).fetchall()
        lines = [
            f"<b>#{i}</b> {esc(n)} · {uzs_fmt(p)} · {'Oylik' if pt=='monthly' else 'Kunlik'} · {s}"
            + (f" · @{esc(un)}" if un else "")
            for i, n, p, s, pt, un in rows
        ]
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

    
