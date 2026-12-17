import os
from MarketappAPI import MarketappClient

TOKEN = os.environ["MARKETAPP_TOKEN"]
_client = None


def client():
    global _client
    if _client is None:
        _client = MarketappClient(api_token=TOKEN)
    return _client


async def gifts_for_rent():
    return await client().get_gifts_available_for_rent()


async def pay_tx(nft):
    # Keyingi bosqichda avtomatik tranzaksiya uchun to'ldiriladi
    return None


async def connect_tonconnect(nft, link):
    return await client().connect_tonconnect(nft, link)
    
