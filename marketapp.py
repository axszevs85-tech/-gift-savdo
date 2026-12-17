import asyncio
import logging
import os
from MarketappAPI import MarketappClient

_client = None


def client():
    global _client
    if _client is None:
        _client = MarketappClient(api_token=os.environ["MARKETAPP_TOKEN"])
    return _client


async def gifts_for_rent():
    page = await client().get_gifts_available_for_rent()
    items = list(page.items)
    cursor = page.cursor
    for _ in range(4):
        if not cursor:
            break
        await asyncio.sleep(1.5)
        try:
            page = await client().get_gifts_available_for_rent(cursor=cursor)
        except Exception as e:
            logging.warning("Keyingi sahifa olinmadi: %s", e)
            break
        items += page.items
        cursor = page.cursor
    logging.info("Giftlar soni: %s", len(items))
    return items


async def pay_tx(nft):
    return None


async def connect_tonconnect(nft, link):
    return await client().connect_tonconnect(nft, link)
