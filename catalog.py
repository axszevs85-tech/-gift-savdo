import logging
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as M
from core import (
    ADMIN_ID, CAT, HOME, PAGE_SIZE, esc, load_catalog, show, ton, view_list,
)

SORTS = {
    "price_asc": "Arzon → qimmat",
    "price_desc": "Qimmat → arzon",
    "name": "Nom bo'yicha",
}


def view(c):
    return c.user_data.setdefault("v", {"sort": "price_asc", "max": None, "q": None})


async def show_list(q, c, page=0, force=False):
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
        info.append(f"≤ {ton(v['max'])} TON")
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
            [B(f"🎁 {g['name'][:22]} · {ton(g['price'])} TON", callback_data=f"g:{g['gid']}")]
        )
    nav = []
    if page > 0:
        nav.append(B("⬅️", callback_data=f"l:{page - 1}"))
    nav.append(B(f"{page + 1}/{pages}", callback_data="noop"))
    if page < pages - 1:
        nav.append(B("➡️", callback_data=f"l:{page + 1}"))
    kb += [nav, tools, [B("🔄 Yangilash", callback_data="refresh"), HOME[0]]]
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
    text = (
        f"🎁 <b>{esc(g['name'])}</b>\n\n"
        f"💎 Kunlik narx: <b>{ton(g['per_day'])} TON</b>\n"
        f"📅 Muddat: <b>{g['days']} kun</b>\n"
        "━━━━━━━━━━━━\n"
        f"💰 Jami: <b>{ton(g['price'])} TON</b>"
    )
    if q.from_user.id == ADMIN_ID:
        base = g.get("base", 0)
        profit = g["price"] - base
        text += (
            "\n\n🔒 <i>Faqat admin uchun</i>\n"
            f"Marketapp narxi: {ton(g.get('base_day', 0))} TON/kun\n"
            f"Marketapp jami: {ton(base)} TON\n"
            f"Foyda: <b>{ton(profit)} TON</b> (tarmoq komissiyasiz)"
        )
    kb = M(
        [
            [B("✅ Ijaraga olish", callback_data=f"b:{gid}")],
            [B("⬅️ Orqaga", callback_data="l:0")],
        ]
    )
    await show(q, text, kb, photo=g["img"])


async def filter_menu(q):
    kb = M(
        [
            [B("≤ 5 TON", callback_data="f:5"), B("≤ 10 TON", callback_data="f:10")],
            [B("≤ 25 TON", callback_data="f:25"), B("≤ 50 TON", callback_data="f:50")],
            [B("Hammasi", callback_data="f:0")],
            [B("⬅️ Orqaga", callback_data="l:0")],
        ]
    )
    await show(q, "🎚 <b>Narx bo'yicha filtr</b>", kb)


async def sort_menu(q):
    kb = [[B(t, callback_data=f"s:{k}")] for k, t in SORTS.items()]
    kb.append([B("⬅️ Orqaga", callback_data="l:0")])
    await show(q, "↕️ <b>Saralash</b>", M(kb))
