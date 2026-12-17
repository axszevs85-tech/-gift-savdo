# Arenda Gift

Telegram giftlarini ijaraga beruvchi bot va Mini App. Narxlar so'mda.

## Imkoniyatlar
- Marketapp'dan jonli gift katalogi (Mini App va bot ichida)
- 1, 3, 7, 14 va 30 kunlik ijara
- Chek orqali to'lov, admin tasdiqlashi
- Buyurtmalar tarixi, referallar sanog'i
- Admin panel: statistika, buyurtmalar, ustama foizi

## Fayllar
| Fayl | Vazifasi |
|---|---|
| `bot.py` | Botni ishga tushirish, buyruqlar |
| `core.py` | Sozlamalar, baza, narx, katalog |
| `flow.py` | Buyurtma, chek, ulash, eslatmalar |
| `catalog.py` | Bot ichidagi katalog |
| `admin.py` | Admin panel |
| `web.py` | Mini App serveri |
| `index.html` | Mini App sahifasi |
| `marketapp.py` | Marketapp API |

## Sozlamalar (Railway → Variables)
| Nomi | Izoh |
|---|---|
| `BOT_TOKEN` | @BotFather bergan token |
| `ADMIN_ID` | Admin Telegram ID |
| `MARKETAPP_TOKEN` | Marketapp API tokeni |
| `CARD_INFO` | To'lov qabul qilinadigan karta |
| `MARKUP_PERCENT` | Ustama foizi (standart 15) |
| `WEBAPP_URL` | Railway domeni, `https://...` |
| `PORT` | `8080` |
| `DB_PATH` | `/data/rent.db` |

## O'rnatish
1. Fayllarni GitHub'ga yuklang.
2. Railway'da repozitoriyni ulang, ishga tushirish buyrug'i: `python bot.py`.
3. Settings → Networking → Generate Domain (port 8080).
4. Volume qo'shing (mount: `/data`).
5. Variables'ni to'ldiring va botga `/start` yozing.

## Buyruqlar
- `/start` — bosh menyu
- `/id` — Telegram ID
- `/admin` — admin panel
- `/markup 15` — ustama foizini o'zgartirish

## Ish jarayoni
Gift tanlanadi → chek yuboriladi → admin tasdiqlaydi → admin Marketapp'da ijaraga oladi → foydalanuvchi fragment.com «Connect TON» havolasini yuboradi → ijara faollashadi.

Tokenlarni hech qachon GitHub'ga yozmang.
