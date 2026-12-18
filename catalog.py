import logging
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as M
from core import (
    ADMIN_ID, CAT, HOME, PAGE_SIZE, WEBAPP_URL,
    calc_rental_quote, esc, gift_durations, load_catalog,
    show, ton, uzs_fmt, view_list,
)

SORTS = {
    "price_asc": "Arzon → qimmat",
    "price_desc": "Qimmat → arzon",
    "name": "Nom bo'yicha",
}


def view(c):
    return c.user_data.setdefault("v", {"sort": "price_asc", "max": None, "q": None})


def webapp_row():
    if WEBAPP_URL:
        return [B("🌐 Sayt (Mini App)da ko'rish", web_app={"url": WEBAPP_URL})]
    return []


async def show_list(q, c, page=0, force=False):
    if WEBAPP_URL and not force and page == 0 and not (view(c).get("q") or view(c).get("max")):
        return await show(
            q,
            "🌐 <b>Giftlar sayt (Mini App)da</b>\n\n"
            "Barcha giftlarni qulay tarzda saytning o'zida ko'ring, muddat yoki oylik obuna tanlang va buyurtma bering.\n\n"
            "Agar tezkor ro'yxat kerak bo'lsa, pastdagi tugmadan foydalaning.",
            M([
                webapp_row(),
                [B("📋 Bot ichida ro'yxatni ochish", callback_data="l:bot:0")],
                HOME,
            ]),
        )
    await _render_bot_list(q, c, page=page, force=force)


async def show_bot_list(q, c, page=0, force=False):
    await _render_bot_list(q, c, page=page, force=force)


async def _render_bot_list(q, c, page=0, force=False):
    try:
        items = await load_catalog(force)
    except Exception as e:
        logging.exception(e)
        return await show(
            q,
            "⚠️ Giftlarni olishda xato. Birozdan so'ng urinib ko'ring.",
            M([[B("🔄 Qayta urinish", callback_data="refresh")], HOME]),
        )
    v = view(c)
    res = view_list(items, v)
    tools = [
        B("🔍 Qidirish", callback_data="srch"),
        B("🎚 Filtr", callback_data="fm"),
        B("↕️ Saralash", callback_data="sm"),
    ]
    info = []
    if v["q"]:
        info.append(f"🔍 {esc(v['q'])}")
    if v["max"]:
        info.append(f"≤ {uzs_fmt(v['max'])}")
    info.append(SORTS.get(v["sort"], ""))
    if not res:
        return await show(
            q,
            "😕 Hech narsa topilmadi.",
            M([tools, [B("♻️ Tozalash", callback_data="rs")], HOME]),
        )
    pages = (len(res) + PAGE_SIZE - 1) // PAGE_SIZE
    page = max(0, min(page, pages - 1))
    kb = []
    for g in res[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]:
        kb.append(
            [B(f"🎁 {g['name'][:20]} · {uzs_fmt(g['price_uzs'])}", callback_data=f"g:{g['gid']}")]
        )
    nav = []
    if page > 0:
        nav.append(B("⬅️", callback_data=f"l:{page - 1}"))
    nav.append(B(f"{page + 1}/{pages}", callback_data="noop"))
    if page < pages - 1:
        nav.append(B("➡️", callback_data=f"l:{page + 1}"))
    kb += [nav, tools]
    if webapp_row():
        kb.append(webapp_row())
    kb.append([B("🔄 Yangilash", callback_data="refresh"), HOME[0]])
    await show(
        q,
        f"🎁 <b>Giftlar</b> · {len(res)} ta\n<i>{' · '.join(info)}</i>\n\nTanlang:",
        M(kb),
    )


async def show_gift(q, c, gid):
    g = CAT["items"].get(gid)
    if not g:
        return await show(
            q,
            "Katalog yangilangan. Qayta oching.",
            M([[B("🎁 Giftlar", callback_data="l:0")], HOME]),
        )
    uid = q.from_user.id
    quote_day = calc_rental_quote(g, g["days"], uid, "days")
    quote_month = calc_rental_quote(g, 30, uid, "monthly")

    text = (
        f"🎁 <b>{esc(g['name'])}</b>\n\n"
        f"💵 Kunlik narx: <b>{uzs_fmt(quote_day['per_day_uzs'])}</b>\n"
        f"📅 Standart muddat ({g['days']} kun): <b>{uzs_fmt(quote_day['price_uzs'])}</b>\n"
        f"🗓 1 oylik obuna (30 kun): <b>{uzs_fmt(quote_month['price_uzs'])}</b>\n"
    )
    if quote_day["discount_pct"] > 0:
        text += f"🎉 4+ ijara chegirirmasi: <b>-{quote_day['discount_pct']:g}%</b> qo'llaniladi\n"

    text += "\n👇 Muddat yoki oylik obunani tanlang:"

    if q.from_user.id == ADMIN_ID:
        profit_uzs = quote_day["price_uzs"] - quote_day["base_uzs"]
        text += (
            "\n\n🔒 <i>Faqat admin uchun</i>\n"
            f"Bazaviy (kunlik): {ton(g.get('base_day', 0))} TON ({uzs_fmt(g.get('base_day_uzs', 0))})\n"
            f"Bazaviy jami ({g['days']} kun): {uzs_fmt(quote_day['base_uzs'])}\n"
            f"Taxminiy foyda: <b>{uzs_fmt(profit_uzs)}</b>"
        )

    rows = []
    dur_btns = []
    for d in gift_durations(g):
        qt = calc_rental_quote(g, d, uid, "days")
        dur_btns.append(B(f"{d} kun · {uzs_fmt(qt['price_uzs'])}", callback_data=f"b:{gid}:{d}:days"))
    for i in range(0, len(dur_btns), 2):
        rows.append(dur_btns[i : i + 2])

    rows.append([
        B(f"🗓 Oylik obuna (30 kun) · {uzs_fmt(quote_month['price_uzs'])}", callback_data=f"b:{gid}:30:monthly")
    ])
    rows.append([B("⬅️ Orqaga", callback_data="l:0")])

    await show(q, text, M(rows), photo=g["img"])


async def filter_menu(q):
    kb = M(
        [
            [B("≤ 75 000 so'm", callback_data="f:75000"), B("≤ 150 000 so'm", callback_data="f:150000")],
            [B("≤ 300 000 so'm", callback_data="f:300000"), B("≤ 600 000 so'm", callback_data="f:600000")],
            [B("Hammasi", callback_data="f:0")],
            [B("⬅️ Orqaga", callback_data="l:0")],
        ]
    )
    await show(q, "🎚 <b>Narx bo'yicha filtr (so'mda)</b>", kb)


async def sort_menu(q):
    kb = [[B(t, callback_data=f"s:{k}")] for k, t in SORTS.items()]
    kb.append([B("⬅️ Orqaga", callback_data="l:0")])
    await show(q, "↕️ <b>Saralash</b>", M(kb))

            
