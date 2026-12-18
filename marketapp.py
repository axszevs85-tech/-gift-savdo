import asyncio
import inspect
import logging
import os
from MarketappAPI import MarketappClient

TOKEN = os.environ["MARKETAPP_TOKEN"]
_client = None


def client():
    global _client
    if _client is None:
        _client = MarketappClient(api_token=TOKEN)
    return _client


async def _fetch(fn):
    params = inspect.signature(fn).parameters
    kw = {}
    for name in ("limit", "count", "page_size", "per_page"):
        if name in params:
            kw[name] = 100
            break
    page = await fn(**kw)
    items = list(page.items)
    cursor = getattr(page, "cursor", None)
    logging.info("%s 1-sahifa: %s ta, cursor: %s", fn.__name__, len(items), bool(cursor))
    for n in range(2, 6):
        if not cursor or "cursor" not in params:
            break
        await asyncio.sleep(1.5)
        try:
            page = await fn(cursor=cursor, **kw)
        except Exception as e:
            logging.warning("Keyingi sahifa olinmadi: %s", e)
            break
        items += page.items
        cursor = getattr(page, "cursor", None)
    return items


async def gifts_for_rent():
    c = client()
    names = [n for n in dir(c) if n.startswith("get_") and "available_for_rent" in n]
    logging.info("Ijara metodlari: %s", names)
    if "get_gifts_available_for_rent" not in names:
        names.append("get_gifts_available_for_rent")
    items, seen = [], set()
    for name in names:
        try:
            part = await _fetch(getattr(c, name))
        except Exception as e:
            logging.warning("%s ishlamadi: %s", name, e)
            if name == "get_gifts_available_for_rent":
                raise
            continue
        for it in part:
            key = getattr(it, "nft_address", None) or id(it)
            if key not in seen:
                seen.add(key)
                items.append(it)
    return items


async def pay_tx(nft):
    # Keyingi bosqichda avtomatik tranzaksiya uchun to'ldiriladi
    return None


async def connect_tonconnect(nft, link):
    return await client().connect_tonconnect(nft, link)
    
