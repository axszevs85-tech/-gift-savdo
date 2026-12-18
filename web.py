import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import time
from urllib.parse import parse_qsl

from aiohttp import web

from core import ADMIN_ID, BOT_TOKEN, CAT, TON_WALLET, add_user, calc_rental_quote, db, load_catalog, rate
from flow import connect_link
from pay import check_ton, prepare_card, prepare_stars, prepare_ton, send_receipt
from shop import (
    create_order, create_shop_order, get_order, order_api, products,
)

BASE = os.path.dirname(os.path.abspath(__file__))
DURATIONS = (1, 3, 7, 14, 30)


def durations(g):
    return [d for d in DURATIONS if d >= min(int(g["days"]), 30)]


def check_user(init_data):
    """Telegram initData imzosini tekshiradi."""
    try:
        data = dict(parse_qsl(init_data or ""))
        sign = data.pop("hash", "")
        text = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
        key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        good = hmac.new(key, text.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sign, good) or time.time() - int(data.get("auth_date", 0)) > 86400:
            raise ValueError
        return json.loads(data["user"])
    except Exception:
        raise web.HTTPUnauthorized()


def fail(msg, status=400):
    return web.json_response({"error": msg}, status=status)


async def read(request):
    body = await request.json()
    user = check_user(body.get("initData"))
    return body, user


def file_handler(name, ctype):
    async def h(request):
        return web.FileResponse(
            os.path.join(BASE, name),
            headers={"Cache-Control": "no-store", "Content-Type": ctype},
        )
    return h


async def api_data(request):
    body, user = await read(request)
    uid = user["id"]
    add_user(uid, user.get("username"))
    await asyncio.to_thread(rate)  # kursni oldindan keshlaydi (event loop bloklanmasin)
    try:
        await load_catalog()
    except Exception as e:
        logging.exception(e)
        if not CAT["items"]:
            return fail("Katalogni olib bo'lmadi", 502)
    items = []
    for g in CAT["items"].values():
        quotes = {d: calc_rental_quote(g, d, uid)["price_uzs"] for d in durations(g)}
        items.append({"id": g["gid"], "kind": g.get("kind", "gifts"), "name": g["name"], "img": g["img"],
                      "dayUzs": g["per_day_uzs"], "quotes": quotes})
    rows = db.execute("SELECT id FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 30", (uid,)).fetchall()
    orders = [order_api(get_order(r[0])) for r in rows]
    invited = db.execute("SELECT COUNT(*) FROM refs WHERE ref=?", (uid,)).fetchone()[0]
    active = db.execute(
        "SELECT COUNT(DISTINCT r.user_id) FROM refs r JOIN orders o ON o.user_id=r.user_id "
        "WHERE r.ref=? AND o.status IN ('active','finished','done')", (uid,)).fetchone()[0]
    return web.json_response({
        "items": items, "orders": orders, "products": products(),
        "invited": invited, "active": active, "bot": request.app["bot"].username,
        "methods": {"card": True, "stars": True, "ton": bool(TON_WALLET)},
        "username": user.get("username") or "",
    })


async def api_order(request):
    body, user = await read(request)
    await asyncio.to_thread(rate)
    await load_catalog()
    g = CAT["items"].get(str(body.get("id")))
    try:
        days = int(body.get("days") or 0)
    except (TypeError, ValueError):
        days = 0
    if not g or days not in durations(g):
        return fail("Gift yoki muddat topilmadi")
    try:
        oid = create_order(user["id"], g, days, body.get("promo"))
    except ValueError as e:
        return fail(str(e))
    return web.json_response({"order": order_api(get_order(oid))})


async def api_shop(request):
    body, user = await read(request)
    try:
        oid = create_shop_order(user["id"], str(body.get("product")), body.get("target"), body.get("promo"))
    except ValueError as e:
        return fail(str(e))
    return web.json_response({"order": order_api(get_order(oid))})


async def api_pay(request):
    body, user = await read(request)
    o = get_order(int(body.get("oid") or 0), user["id"])
    if not o or o["status"] != "waiting_payment":
        return fail("Buyurtma to'lovga ochiq emas")
    method = body.get("method")
    try:
        if method == "card":
            out = prepare_card(o["id"])
        elif method == "ton":
            await asyncio.to_thread(rate)
            out = prepare_ton(o["id"])
        elif method == "stars":
            out = await prepare_stars(request.app["bot"], o["id"])
        else:
            return fail("To'lov usuli noto'g'ri")
    except ValueError as e:
        return fail(str(e))
    except Exception as e:
        logging.exception(e)
        return fail("To'lovni tayyorlab bo'lmadi", 500)
    return web.json_response(out)


async def api_status(request):
    body, user = await read(request)
    o = get_order(int(body.get("oid") or 0), user["id"])
    if not o:
        return fail("Topilmadi", 404)
    if o["status"] == "waiting_payment" and o["method"] == "ton":
        await check_ton(request.app["bot"])
        o = get_order(o["id"])
    return web.json_response({"order": order_api(o)})


async def api_receipt(request):
    body, user = await read(request)
    try:
        img = base64.b64decode(str(body.get("image", "")).split(",", 1)[-1])
        if not img or len(img) > 8 * 1024 * 1024:
            raise ValueError
    except Exception:
        return fail("Rasm noto'g'ri")
    try:
        await send_receipt(request.app["bot"], int(body.get("oid") or 0), user["id"], user.get("username"), img)
    except ValueError as e:
        return fail(str(e))
    except Exception as e:
        logging.exception(e)
        return fail("Chek yuborilmadi, qayta urinib ko'ring", 500)
    return web.json_response({"ok": True})


async def api_link(request):
    body, user = await read(request)
    try:
        await connect_link(user["id"], int(body.get("oid") or 0), body.get("link"))
    except ValueError as e:
        return fail(str(e))
    return web.json_response({"ok": True})


async def api_cancel(request):
    body, user = await read(request)
    cur = db.execute(
        "UPDATE orders SET status='cancelled' WHERE id=? AND user_id=? AND status='waiting_payment'",
        (int(body.get("oid") or 0), user["id"]))
    db.commit()
    return web.json_response({"ok": bool(cur.rowcount)})


async def start_web(app):
    site = web.Application(client_max_size=10 * 1024 * 1024)
    site["bot"] = app.bot
    site.add_routes([
        web.get("/", file_handler("index.html", "text/html")),
        web.get("/style.css", file_handler("style.css", "text/css")),
        web.get("/app.js", file_handler("app.js", "application/javascript")),
        web.get("/pay.js", file_handler("pay.js", "application/javascript")),
        web.post("/api/data", api_data),
        web.post("/api/order", api_order),
        web.post("/api/shop", api_shop),
        web.post("/api/pay", api_pay),
        web.post("/api/status", api_status),
        web.post("/api/receipt", api_receipt),
        web.post("/api/link", api_link),
        web.post("/api/cancel", api_cancel),
    ])
    runner = web.AppRunner(site)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", "8080"))).start()
        
