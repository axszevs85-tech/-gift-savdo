import os
from MarketappAPI import MarketappClient

TOKEN = os.environ["MARKETAPP_TOKEN"]


def client():
    return MarketappClient(api_token=TOKEN)


async def gifts_for_rent():
    async with client() as c:
        return await c.get_gifts_available_for_rent()


async def pay_tx(nft):
    # TODO: rent_nft imzosi aniqlangach to'ldiramiz
    return None


async def connect_tonconnect(nft, link):
    # TODO: imzo aniqlangach tekshiramiz
    async with client() as c:
        return await c.connect_tonconnect(nft, link)
