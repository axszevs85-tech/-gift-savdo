import asyncio
import json
import logging
import math
import re
import sqlite3
import time
import urllib.request

from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as M, LabeledPrice
from telegram.constants import ParseMode

import marketapp as ma
from core import (
    ADMIN_ID, CARD, STAR_UZS, TON_WALLET, TONCENTER_KEY,
    db, esc, rate, ton, uzs_fmt,
)
from shop import consume_promo, get_order

METHODS_LABEL = {"card": "💳 Karta", "ton": "💎 TON", "stars": "⭐ Stars"}


# ------------------------------------------------ to'lov usulini tayyorlash


def prepare_card(oid):
    db.execute(
        "UPDATE orders SET method='card' WHERE id=? AND status='waiting_payment'", (oid,)
    )
    db.commit()
    o = get_order(oid)
    return {"method": "card", "card": CARD, "amount": o["price"]}


def prepare_ton(oid):
    if not TON_WALLET:
        raise ValueError("TON to'lovi sozlanmagan")
    o = get_order(oid)
    amount = math.ceil(o["price"] / rate() * 1000) / 1000  # 3 xona, yuqoriga
    amount = max(amount, 0.01)
    db.execute(
        "UPDATE orders SET method='ton', ton_amount=? WHERE id=? AND status='waiting_payment'",
        (amount, oid),
    )
    db.commit()
    nano = int(round(amount * 1e9))
    comment = f"AG{oid}"
    q = f"amount={nano}&text={comment}"
    return {
        "method": "ton",
        "address": TON_WALLET,
        "amount": ton(amount),
        "comment": comment,
        "link": f"ton://transfer/{TON_WALLET}?{q}",
        "tonkeeper": f"https://app.tonkeeper.com/transfer/{TON_WALLET}?{q}",
    }


async def prepare_stars(bot, oid):
    o = get_order(oid)
    stars = max(1, math.ceil(o["price"] / STAR_UZS))
    db.execute(
        "UPDATE orders SET method='stars', stars=? WHERE id=? AND status='waiting_payment'",
        (stars, oid),
    )
    db.commit()
    link = await bot.create_invoice_link(
        title=o["name"][:32] or "Buyurtma",
        description=f"Buyurtma #{oid}",
        payload=f"ord:{oid}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(f"Buyurtma #{oid}", stars)],
    )
    return {"method": "stars", "invoice": link, "stars": stars}


# ------------------------------------------------ to'lov tasdiqlash


async def mark_paid(bot, oid, method, ref=None):
    """To'lovni atomik tasdiqlaydi (ikki marta o'tmaydi) va buyurtmani bajaradi."""
    try:
        cur = db.execute(
            "UPDATE orders SET status='preparing', method=?, tx_hash=COALESCE(?,tx_hash), "
            "paid_at=? WHERE id=? AND status IN ('waiting_payment','paid_check')",
            (method, ref, int(time.time()), oid),
        )
        db.commit()
    except sqlite3.IntegrityError:
        logging.warning("Bu tranzaksiya avval ishlatilgan: %s", ref)
        return False
    if cur.rowcount != 1:
        return False
    o = get_order(oid)
    consume_promo(o["promo"])
    await fulfil(bot, o, method)
    return True


async def _say(bot, chat, text, **kw):
    try:
        await bot.send_message(chat, text, parse_mode=ParseMode.HTML, **kw)
    except Exception as e:
        logging.warning("Xabar bormadi (%s): %s", chat, e)


async def fulfil(bot, o, method):
    oid, uid, name = o["id"], o["user_id"], esc(o["name"])
    how = METHODS_LABEL.get(method, method)
    if o["kind"] == "shop":
        db.execute("UPDATE orders SET status='fulfilling' WHERE id=?", (oid,))
        db.commit()
        await _say(
            bot, ADMIN_ID,
            f"🛍 <b>Yangi buyurtma #{oid}</b> ({how}, to'langan)\n"
            f"📦 {name}\n👤 Kimga: <b>{esc(o['target'])}</b>\n"
            f"💰 {uzs_fmt(o['price'])}\n🆔 Mijoz ID: <code>{uid}</code>\n\n"
            "Fragment orqali yuboring va tugma bosing:",
            reply_markup=M([[B("✅ Bajarildi", callback_data=f"done:{oid}")]]),
        )
        return await _say(
            bot, uid,
            f"✅ <b>#{oid} to'lovi qabul qilindi!</b>\n{name} tez orada "
            f"<b>{esc(o['target'])}</b> ga yuboriladi.",
        )

    # ---- ijara: Marketapp bo'yicha tranzaksiya
    tx = None
    try:
        tx = await ma.pay_tx(o["nft"])
    except Exception as e:
        logging.exception(e)
        tx = f"Avtomatik tranzaksiya xatosi: {e}"
    if tx is True:  # to'liq avtomatik to'langan
        db.execute("UPDATE orders SET status='waiting_link' WHERE id=?", (oid,))
        db.commit()
        await _say(
            bot, uid,
            f"✅ <b>#{oid} ({name}) to'lovi qabul qilindi!</b>\n\n"
            "Mini App → «Ijaralarim» bo'limida fragment.com «Connect TON» "
            "havolasini yuboring.",
        )
        return await _say(bot, ADMIN_ID, f"🤖 #{oid} ({how}) avtomatik bajarildi.")
    db.execute("UPDATE orders SET status='waiting_wallet' WHERE id=?", (oid,))
    db.commit()
    body = str(tx)[:3000] if tx else "Marketapp'da qo'lda ijaraga oling."
    await _say(
        bot, ADMIN_ID,
        f"💰 <b>#{oid}</b> to'landi ({how}, {uzs_fmt(o['price'])}).\n{esc(name)}\n\n{esc(body)}",
        reply_markup=M([[B("💎 Hamyonda to'ladim", callback_data=f"paid:{oid}")]]),
    )
    await _say(
        bot, uid,
        f"✅ <b>#{oid} ({name}) to'lovingiz qabul qilindi!</b>\n"
        "Tayyorlov boshlandi, tez orada havola so'raladi.",
    )


# ------------------------------------------------ karta cheki


async def send_receipt(bot, oid, uid, username, image: bytes):
    cur = db.execute(
        "UPDATE orders SET status='paid_check', method='card' "
        "WHERE id=? AND user_id=? AND status='waiting_payment'",
        (oid, uid),
    )
    db.commit()
    if cur.rowcount != 1:
        raise ValueError("Bu buyurtmaga chek yuborib bo'lmaydi")
    o = get_order(oid)
    who = ("@" + esc(username)) if username else "username yo'q"
    extra = f"\n👤 Kimga: <b>{esc(o['target'])}</b>" if o["kind"] == "shop" else (
        f"\n📅 Muddat: {o['days']} kun"
    )
    await bot.send_photo(
        ADMIN_ID, image,
        caption=(
            f"🔔 <b>Yangi chek!</b>\n🧾 Buyurtma #{oid}: <b>{esc(o['name'])}</b>{extra}\n"
            f"💰 Summa: <b>{uzs_fmt(o['price'])}</b>\n👤 Mijoz: {who}\n🆔 ID: <code>{uid}</code>"
        ),
        parse_mode=ParseMode.HTML,
        reply_markup=M(
            [[B("✅ To'lov keldi", callback_data=f"ok:{oid}"),
              B("❌ Rad etish", callback_data=f"no:{oid}")]]
        ),
    )


# ------------------------------------------------ TON avtomatik tekshiruv

_ton_lock = asyncio.Lock()
_ton_last = [0.0]


def _fetch_txs():
    url = (
        "https://toncenter.com/api/v2/getTransactions"
        f"?address={TON_WALLET}&limit=60&archival=false"
    )
    headers = {"X-API-Key": TONCENTER_KEY} if TONCENTER_KEY else {}
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=10) as r:
        data = json.load(r)
    return data.get("result") or []


async def check_ton(bot, min_gap=4.0):
    """Hamyonga kelgan o'tkazmalarni buyurtma izohi (AG<id>) bo'yicha topadi."""
    if not TON_WALLET:
        return 0
    if time.time() - _ton_last[0] < min_gap:
        return 0
    async with _ton_lock:
        if time.time() - _ton_last[0] < min_gap:
            return 0
        _ton_last[0] = time.time()
        pending = {
            r[0]: r[1]
            for r in db.execute(
                "SELECT id, ton_amount FROM orders "
                "WHERE status='waiting_payment' AND method='ton'"
            )
        }
        if not pending:
            return 0
        try:
            txs = await asyncio.to_thread(_fetch_txs)
        except Exception as e:
            logging.warning("TON tekshiruvi xato: %s", e)
            return 0
        done = 0
        for tx in txs:
            m = tx.get("in_msg") or {}
            if not m.get("source"):
                continue
            hit = re.fullmatch(r"AG(\d+)", (m.get("message") or "").strip())
            if not hit:
                continue
            oid = int(hit.group(1))
            if oid not in pending:
                continue
            value = int(m.get("value") or 0)
            if value < pending[oid] * 1e9 * 0.99:  # 1% tolerantlik
                logging.info("TON #%s: summa kam (%s nano)", oid, value)
                continue
            h = (tx.get("transaction_id") or {}).get("hash")
            if h and await mark_paid(bot, oid, "ton", ref=h):
                done += 1
        return done
