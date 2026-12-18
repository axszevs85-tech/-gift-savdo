import hashlib, hmac, json, logging, os, time
from urllib.parse import parse_qsl
from aiohttp import web
from core import BOT_TOKEN, add_user, CAT, calc_rental_quote, db, load_catalog
from flow import STATUS, create_order, durations, order_message

BASE = os.path.dirname(os.path.abspath(__file__))


def check_user(init_data):
    """Telegram initData imzosini tekshiradi."""
    data = dict(parse_qsl(init_data or ""))
    sign = data.pop("hash", "")
    text = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    good = hmac.new(key, text.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sign, good) or time.time() - int(data.get("auth_date", 0)) > 86400:
        raise web.HTTPUnauthorized()
    return json.loads(data["user"])


async def index(request):
    return web.FileResponse(os.path.join(BASE, "index.html"), headers={"Cache-Control": "no-store"})


async def api_data(request):
    body = await request.json()
    user = check_user(body.get("initData"))
    uid = user["id"]
    add_user(uid, user.get("username"))
    try:
        await load_catalog()
    except Exception as e:
        logging.exception(e)
        if not CAT["items"]:
            return web.json_response({"error": "Katalogni olib bo'lmadi"}, status=502)
    items = []
    for g in CAT["items"].values():
        quotes = {d: calc_rental_quote(g, d, uid)["price_uzs"] for d in durations(g)}
        items.append({"id": g["gid"], "kind": g.get("kind", "gifts"), "name": g["name"], "img": g["img"],
                      "dayUzs": g["per_day_uzs"], "quotes": quotes})
    orders = [
        {"id": i, "name": n, "days": d, "price": p, "status": STATUS.get(s, s), "ends": e}
        for i, n, d, p, s, e in db.execute(
            "SELECT id,name,days,price,status,ends FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 20", (uid,))
    ]
    invited = db.execute("SELECT COUNT(*) FROM refs WHERE ref=?", (uid,)).fetchone()[0]
    active = db.execute(
        "SELECT COUNT(DISTINCT r.user_id) FROM refs r JOIN orders o ON o.user_id=r.user_id "
        "WHERE r.ref=? AND o.status IN ('active','finished')", (uid,)).fetchone()[0]
    return web.json_response({"items": items, "orders": orders, "invited": invited,
                              "active": active, "bot": request.app["bot"].username})


async def api_order(request):
    body = await request.json()
    uid = check_user(body.get("initData"))["id"]
    await load_catalog()
    g = CAT["items"].get(str(body.get("id")))
    days = int(body.get("days") or 0)
    if not g or days not in durations(g):
        return web.json_response({"error": "Gift yoki muddat topilmadi"}, status=400)
    oid, quote = create_order(uid, g, days)
    try:
        await order_message(request.app["bot"], uid, oid, g, quote)
    except Exception as e:
        logging.warning("Buyurtma xabari bormadi: %s", e)
        return web.json_response({"error": "Avval botda /start bosing"}, status=400)
    return web.json_response({"ok": True})


async def start_web(app):
    site = web.Application()
    site["bot"] = app.bot
    site.add_routes([web.get("/", index), web.post("/api/data", api_data), web.post("/api/order", api_order)])
    runner = web.AppRunner(site)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", "8080"))).start()
    
