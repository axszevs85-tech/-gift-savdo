import time
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as M
from telegram.constants import ParseMode
from core import (
    ADMIN_ID, CAT, PAID_STATUSES,
    db, esc, markup, move_status, set_setting, show, uzs_fmt,
)
from pay import mark_paid
from shop import DEFAULTS, product_cost, product_price

BACK = M([[B("⬅️ Panel", callback_data="a:panel")]])


def is_admin(u):
    return bool(u.effective_user and u.effective_user.id == ADMIN_ID and u.message)


def panel_kb():
    return M(
        [
            [
                B("📊 Statistika", callback_data="a:stats"),
                B("🧾 Buyurtmalar", callback_data="a:orders"),
            ],
            [
                B("💹 Ustama foizi", callback_data="a:markup"),
                B("🏷 Narxlar", callback_data="a:prices"),
            ],
            [B("🎟 Promokodlar", callback_data="a:promos")],
        ]
    )


async def admin_cmd(u, c):
    if is_admin(u):
        await u.message.reply_text(
            "🛠 <b>Admin panel</b>", parse_mode=ParseMode.HTML, reply_markup=panel_kb()
        )


async def markup_cmd(u, c):
    if not is_admin(u):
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


async def promo_cmd(u, c):
    """/promo KOD FOIZ SONI  — yaratish; /promo KOD 0 — o'chirish."""
    if not is_admin(u):
        return
    try:
        code = c.args[0].strip().upper()
        pct = float(c.args[1].replace(",", "."))
        uses = int(c.args[2]) if len(c.args) > 2 else 100
        if not 0 <= pct <= 90 or uses < 1:
            raise ValueError
    except (IndexError, ValueError):
        return await u.message.reply_text(
            "Namuna: /promo YANGI10 10 50\n(kod, chegirma %, necha marta)\n"
            "O'chirish: /promo YANGI10 0"
        )
    if pct == 0:
        db.execute("DELETE FROM promos WHERE code=?", (code,))
        db.commit()
        return await u.message.reply_text(f"🗑 {code} o'chirildi.")
    db.execute(
        "INSERT OR REPLACE INTO promos(code,pct,uses) VALUES(?,?,?)", (code, pct, uses)
    )
    db.commit()
    await u.message.reply_text(f"✅ {code}: -{pct:g}%, {uses} marta.")


async def price_cmd(u, c):
    """/price ID NARX [TANNARX] — Stars/Premium narxini o'zgartirish."""
    if not is_admin(u):
        return
    try:
        pid = c.args[0]
        if pid not in DEFAULTS:
            raise ValueError
        price = int(c.args[1])
        cost = int(c.args[2]) if len(c.args) > 2 else None
    except (IndexError, ValueError):
        return await u.message.reply_text(
            "Namuna: /price prem_3 170000 150000\n(ID, narx, tannarx)\nIDlar: "
            + ", ".join(DEFAULTS)
        )
    set_setting(f"price_{pid}", price)
    if cost is not None:
        set_setting(f"cost_{pid}", cost)
    await u.message.reply_text(f"✅ {pid}: {uzs_fmt(price)}")


async def sig(u, c):
    """Vaqtinchalik: Marketapp SDK modellarini ko'rsatadi."""
    if not is_admin(u):
        return
    from MarketappAPI.types import models as m

    out = []
    for n in dir(m):
        cls = getattr(m, n)
        if ("Rent" in n or "TonConnect" in n) and hasattr(cls, "model_fields"):
            f = ", ".join(f"{k}: {v.annotation}" for k, v in cls.model_fields.items())
            out.append(f"{n}: {f}")
    await u.message.reply_text(("\n\n".join(out) or "topilmadi")[:3500])


# ------------------------------------------------ buyurtma tugmalari


async def approve(oid, c):
    if not await mark_paid(c.bot, oid, "card"):
        await c.bot.send_message(ADMIN_ID, f"#{oid} allaqachon ko'rib chiqilgan.")


async def reject(oid, c):
    if not move_status(oid, "paid_check", "waiting_payment"):
        return await c.bot.send_message(ADMIN_ID, f"#{oid} allaqachon ko'rib chiqilgan.")
    uid = db.execute("SELECT user_id FROM orders WHERE id=?", (oid,)).fetchone()[0]
    await c.bot.send_message(
        uid,
        f"❌ Buyurtma #{oid}: chek tasdiqlanmadi. Mini App → «Ijaralarim» dan "
        "to'g'ri chekni qayta yuboring.",
    )
    await c.bot.send_message(ADMIN_ID, f"#{oid} rad etildi.")


async def wallet_paid(oid, c):
    if not move_status(oid, "waiting_wallet", "waiting_link"):
        return await c.bot.send_message(ADMIN_ID, f"#{oid} allaqachon ko'rib chiqilgan.")
    uid = db.execute("SELECT user_id FROM orders WHERE id=?", (oid,)).fetchone()[0]
    await c.bot.send_message(
        uid,
        "✅ <b>Tayyor!</b>\n\nMini App → «Ijaralarim» bo'limida fragment.com → "
        "«Connect TON» havolasini yuboring.",
        parse_mode=ParseMode.HTML,
    )


async def shop_done(oid, c):
    if not move_status(oid, "fulfilling", "done"):
        return await c.bot.send_message(ADMIN_ID, f"#{oid} allaqachon ko'rib chiqilgan.")
    uid, name, target = db.execute(
        "SELECT user_id,name,target FROM orders WHERE id=?", (oid,)
    ).fetchone()
    try:
        await c.bot.send_message(
            uid,
            f"🎉 <b>#{oid}</b>: {esc(name)} <b>{esc(target)}</b> ga yuborildi!",
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        pass
    await c.bot.send_message(ADMIN_ID, f"#{oid} bajarildi ✅")


def _stats_text():
    ph = ",".join("?" * len(PAID_STATUSES))
    users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    total = db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    n, s, b = db.execute(
        f"SELECT COUNT(*), COALESCE(SUM(price),0), COALESCE(SUM(base_price),0) "
        f"FROM orders WHERE status IN ({ph})",
        PAID_STATUSES,
    ).fetchone()
    act = db.execute("SELECT COUNT(*) FROM orders WHERE status='active'").fetchone()[0]
    shop_n = db.execute(
        f"SELECT COUNT(*) FROM orders WHERE kind='shop' AND status IN ({ph})", PAID_STATUSES
    ).fetchone()[0]
    monthly_n = db.execute(
        f"SELECT COUNT(*) FROM orders WHERE status IN ({ph}) AND plan_type='monthly'",
        PAID_STATUSES,
    ).fetchone()[0]
    disc_n = db.execute(
        f"SELECT COUNT(*) FROM orders WHERE status IN ({ph}) AND discount_pct > 0",
        PAID_STATUSES,
    ).fetchone()[0]
    by = {
        m: k
        for m, k in db.execute(
            f"SELECT COALESCE(method,'-'), COUNT(*) FROM orders "
            f"WHERE status IN ({ph}) GROUP BY method",
            PAID_STATUSES,
        )
    }

    def period(since):
        rs, rb, rn = db.execute(
            f"SELECT COALESCE(SUM(price),0), COALESCE(SUM(base_price),0), COUNT(*) "
            f"FROM orders WHERE status IN ({ph}) AND created>=?",
            (*PAID_STATUSES, since),
        ).fetchone()
        return rn, max(0.0, float(rs) - float(rb))

    now = int(time.time())
    day0 = (now + 18000) // 86400 * 86400 - 18000  # Toshkent bo'yicha bugun 00:00
    t_n, t_p = period(day0)
    w_n, w_p = period(now - 7 * 86400)
    m_n, m_p = period(now - 30 * 86400)
    run = db.execute(
        "SELECT COALESCE(SUM((price-base_price)*1.0/MAX(days,1)),0) "
        "FROM orders WHERE status='active'"
    ).fetchone()[0]
    run = max(0.0, float(run))
    return (
        "📊 <b>Statistika</b>\n\n"
        f"👥 Foydalanuvchilar: <b>{users}</b>\n"
        f"🧾 Buyurtmalar: <b>{total}</b>\n"
        f"💰 To'langanlar: <b>{n}</b> ta · <b>{uzs_fmt(s)}</b>\n"
        f"📈 Taxminiy foyda: <b>{uzs_fmt(max(0.0, float(s) - float(b)))}</b>\n"
        f"\n💵 <b>Foyda</b>\n"
        f"Bugun: <b>{uzs_fmt(t_p)}</b> ({t_n} ta)\n"
        f"7 kun: <b>{uzs_fmt(w_p)}</b> ({w_n} ta)\n"
        f"30 kun: <b>{uzs_fmt(m_p)}</b> ({m_n} ta)\n"
        f"Faol ijaralardan kuniga: <b>{uzs_fmt(run)}</b>\n"
        f"Faol ijaralardan oyiga: <b>{uzs_fmt(run * 30)}</b>\n\n"
        f"💳 Karta: <b>{by.get('card', 0)}</b> · 💎 TON: <b>{by.get('ton', 0)}</b> · "
        f"⭐ Stars: <b>{by.get('stars', 0)}</b>\n"
        f"✅ Faol ijaralar: <b>{act}</b>\n"
        f"🛍 Stars/Premium: <b>{shop_n}</b> ta\n"
        f"🗓 Oylik obunalar: <b>{monthly_n}</b> ta\n"
        f"🎉 4+ chegirmali: <b>{disc_n}</b> ta"
    )


async def admin_cb(q, c, d):
    if d == "a:panel":
        await show(q, "🛠 <b>Admin panel</b>", panel_kb())
    elif d == "a:stats":
        await show(q, _stats_text(), BACK)
    elif d == "a:orders":
        rows = db.execute(
            "SELECT o.id,o.name,o.price,o.status,o.kind,o.method,u.username "
            "FROM orders o LEFT JOIN users u ON u.id=o.user_id ORDER BY o.id DESC LIMIT 10"
        ).fetchall()
        lines = [
            f"<b>#{i}</b> {esc(n)} · {uzs_fmt(p)} · {s} · {m or '-'}"
            + (f" · @{esc(un)}" if un else "")
            for i, n, p, s, k, m, un in rows
        ]
        await show(
            q, "🧾 <b>Oxirgi buyurtmalar</b>\n\n" + ("\n".join(lines) or "Hozircha yo'q."), BACK
        )
    elif d == "a:markup":
        await show(
            q,
            f"💹 Joriy ustama: <b>{markup():g}%</b>\n\nO'zgartirish: <code>/markup 15</code>",
            BACK,
        )
    elif d == "a:prices":
        lines = [
            f"<code>{pid}</code> · {uzs_fmt(product_price(pid))} (tannarx {uzs_fmt(product_cost(pid))})"
            for pid in DEFAULTS
        ]
        await show(
            q,
            "🏷 <b>Stars / Premium narxlari</b>\n\n" + "\n".join(lines)
            + "\n\nO'zgartirish: <code>/price prem_3 170000 150000</code>",
            BACK,
        )
    elif d == "a:promos":
        rows = db.execute("SELECT code,pct,uses FROM promos ORDER BY code").fetchall()
        lines = [f"<code>{esc(k)}</code> · -{p:g}% · {u} marta qoldi" for k, p, u in rows]
        await show(
            q,
            "🎟 <b>Promokodlar</b>\n\n" + ("\n".join(lines) or "Hozircha yo'q.")
            + "\n\nYaratish: <code>/promo YANGI10 10 50</code>\nO'chirish: <code>/promo YANGI10 0</code>",
            BACK,
        )
    elif d.startswith("ok:"):
        await approve(int(d[3:]), c)
    elif d.startswith("no:"):
        await reject(int(d[3:]), c)
    elif d.startswith("paid:"):
        await wallet_paid(int(d[5:]), c)
    elif d.startswith("done:"):
        await shop_done(int(d[5:]), c)
                                
