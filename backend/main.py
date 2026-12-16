import os
from datetime import datetime
from typing import Any, Dict, List

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ALLOWED_ORIGINS_RAW = os.getenv("ALLOWED_ORIGINS", "https://rakhmonov044.github.io")
MINI_APP_URL = os.getenv(
    "MINI_APP_URL",
    "https://rakhmonov044.github.io/oqsuv-choyxonasi-app/",
).strip()

origins = [o.strip() for o in ALLOWED_ORIGINS_RAW.split(",") if o.strip()]
if "*" not in origins and "https://rakhmonov044.github.io" not in origins:
    origins.append("https://rakhmonov044.github.io")

app = FastAPI(title="Oqsuv Choyxonasi Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins if origins else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

ORDERS_DB: List[Dict[str, Any]] = []
ORDER_COUNTER = 100


async def send_telegram_message(chat_id: int, text: str, with_webapp: bool = True) -> None:
    if not BOT_TOKEN:
        return

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload: Dict[str, Any] = {
        "chat_id": chat_id,
        "text": text,
    }

    if with_webapp and MINI_APP_URL.startswith("https://"):
        payload["reply_markup"] = {
            "inline_keyboard": [
                [
                    {
                        "text": "Oqsuv Choyxona Mini App",
                        "web_app": {"url": MINI_APP_URL},
                    }
                ]
            ]
        }

    async with httpx.AsyncClient(timeout=20.0) as client:
        await client.post(url, json=payload)


@app.get("/")
async def root() -> Dict[str, Any]:
    return {
        "ok": True,
        "service": "oqsuv-choyxonasi-app",
        "orders_count": len(ORDERS_DB),
    }


@app.get("/health")
async def health() -> Dict[str, Any]:
    return {"ok": True, "status": "live"}


@app.post("/webhook")
async def telegram_webhook(request: Request) -> JSONResponse:
    try:
        update = await request.json()
    except Exception:
        return JSONResponse({"ok": True})

    message = update.get("message") or update.get("edited_message")
    if message:
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        text = (message.get("text") or "").strip()

        if chat_id:
            if text.startswith("/start"):
                await send_telegram_message(
                    chat_id=chat_id,
                    text=(
                        "Assalomu alaykum! O‘qchi Oqsuv Choyxonasi botiga xush kelibsiz.\n"
                        "Menyuni ko‘rish va buyurtma berish uchun pastdagi tugmani bosing:"
                    ),
                    with_webapp=True,
                )
            elif text == "/help":
                await send_telegram_message(
                    chat_id=chat_id,
                    text="Buyurtma berish uchun /start bosing yoki Mini App tugmasini oching.",
                    with_webapp=True,
                )
            else:
                await send_telegram_message(
                    chat_id=chat_id,
                    text="Buyurtmalar va menyu Mini App orqali qabul qilinadi. Pastdagi tugmani bosing:",
                    with_webapp=True,
                )

    callback = update.get("callback_query")
    if callback and BOT_TOKEN:
        callback_id = callback.get("id")
        if callback_id:
            async with httpx.AsyncClient(timeout=15.0) as client:
                await client.post(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/answerCallbackQuery",
                    json={"callback_query_id": callback_id},
                )

    return JSONResponse({"ok": True})


@app.get("/api/orders")
async def get_orders() -> Dict[str, Any]:
    return {"ok": True, "orders": ORDERS_DB}


@app.post("/api/orders")
async def create_order(request: Request) -> JSONResponse:
    global ORDER_COUNTER
    try:
        data = await request.json()
    except Exception:
        data = {}

    ORDER_COUNTER += 1
    chat_id = data.get("chat_id")
    status = data.get("status", "Yangi")
    customer_name = data.get("customer_name", "Mehmon")
    total = data.get("total", 0)

    order = {
        "id": ORDER_COUNTER,
        "chat_id": chat_id,
        "status": status,
        "created_at": datetime.utcnow().isoformat() + "Z",
        "payload": data,
    }
    ORDERS_DB.insert(0, order)

    if chat_id:
        await send_telegram_message(
            chat_id=int(chat_id),
            text=(
                f"Buyurtmangiz qabul qilindi (#{ORDER_COUNTER})!\n"
                f"Mijoz: {customer_name}\n"
                f"Jami: {total} so‘m\n"
                f"Holati: {status}"
            ),
            with_webapp=False,
        )

    return JSONResponse({"ok": True, "order": order, "orders": ORDERS_DB})


@app.post("/api/orders/{order_id}/status")
async def update_order_status(order_id: int, request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        body = {}

    new_status = (body.get("status") or "").strip()
    if not new_status:
        return JSONResponse({"ok": False, "error": "Holat ko‘rsatilmagan"}, status_code=400)

    for order in ORDERS_DB:
        if order["id"] == order_id:
            order["status"] = new_status
            if isinstance(order.get("payload"), dict):
                order["payload"]["status"] = new_status

            chat_id = order.get("chat_id")
            if chat_id:
                await send_telegram_message(
                    chat_id=int(chat_id),
                    text=(
                        f"Buyurtma #{order_id} holati yangilandi!\n"
                        f"Yangi holat: {new_status}"
                    ),
                    with_webapp=False,
                )

            return JSONResponse({"ok": True, "order": order, "orders": ORDERS_DB})

    return JSONResponse({"ok": False, "error": "Buyurtma topilmadi"}, status_code=404)