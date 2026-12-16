import os
import random
from datetime import datetime, timezone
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

OWNER_ID = 606993130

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

STAFF_DB: List[Dict[str, Any]] = []
WAITER_FEE_PER_GUEST = 2000


def default_places() -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for i in range(1, 7):
        items.append({
            "key": f"stol_{i}",
            "name": f"Stol {i}",
            "kind": "stol",
            "info": "Zal",
            "guests": 0,
            "waiter_id": None,
            "waiter_name": "",
            "view_code": f"{random.randint(1000, 9999)}",
            "items": [],
        })
    for i in range(1, 9):
        items.append({
            "key": f"xona_{i}",
            "name": f"Xona {i}",
            "kind": "xona",
            "info": "Alohida xona",
            "guests": 0,
            "waiter_id": None,
            "waiter_name": "",
            "view_code": f"{random.randint(1000, 9999)}",
            "items": [],
        })
    return items


PLACES_DB: List[Dict[str, Any]] = default_places()


def get_role_by_tg_id(tg_id: Any) -> str:
    try:
        uid = int(tg_id)
    except (TypeError, ValueError):
        return "guest"
    if uid == OWNER_ID:
        return "owner"
    for s in STAFF_DB:
        if int(s.get("id", 0)) == uid:
            return str(s.get("role", "guest"))
    return "guest"


async def send_tg(chat_id: int, text: str, with_webapp: bool = False) -> None:
    if not BOT_TOKEN:
        return
    payload: Dict[str, Any] = {"chat_id": int(chat_id), "text": text}
    if with_webapp and MINI_APP_URL.startswith("https://"):
        payload["reply_markup"] = {
            "inline_keyboard": [[{"text": "Oqsuv Choyxona Mini App", "web_app": {"url": MINI_APP_URL}}]]
        }
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            await client.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", json=payload)
    except httpx.HTTPError:
        pass


@app.get("/")
async def root() -> Dict[str, Any]:
    return {
        "ok": True,
        "service": "oqsuv-choyxonasi-app",
        "orders_count": len(ORDERS_DB),
        "waiter_fee_per_guest": WAITER_FEE_PER_GUEST,
    }


@app.post("/webhook")
async def webhook(request: Request) -> JSONResponse:
    try:
        update = await request.json()
    except Exception:
        return JSONResponse({"ok": True})

    msg = update.get("message") or update.get("edited_message")
    if msg and (msg.get("chat") or {}).get("id"):
        chat_id = int(msg["chat"]["id"])
        text = (msg.get("text") or "").strip()
        role = get_role_by_tg_id(chat_id)

        if text.startswith("/start"):
            if role == "waiter":
                await send_tg(
                    chat_id,
                    "Assalomu alaykum, Ofitsiant! Sizga faqat Ofitsiant bo‘limi ochiladi.\nPastdagi tugmani bosing:",
                    True,
                )
            elif role == "cashier":
                await send_tg(
                    chat_id,
                    "Assalomu alaykum, Kassir! Sizga faqat Kassa bo‘limi ochiladi.\nPastdagi tugmani bosing:",
                    True,
                )
            elif role == "owner":
                await send_tg(
                    chat_id,
                    "Assalomu alaykum, Glavniy Admin! O‘qchi Oqsuv Choyxonasi boshqaruv paneli tayyor.\nYaratuvchi: @Rakhmonov_U",
                    True,
                )
            elif role == "admin":
                await send_tg(
                    chat_id,
                    "Assalomu alaykum, Admin! O‘qchi Oqsuv Choyxonasi Mini App ga kiring:",
                    True,
                )
            else:
                await send_tg(
                    chat_id,
                    "Assalomu alaykum! O‘qchi Oqsuv Choyxonasi botiga xush kelibsiz.\nMenyu va buyurtma uchun pastdagi tugmani bosing:\nYaratuvchi: @Rakhmonov_U",
                    True,
                )
        else:
            await send_tg(chat_id, "Davom etish uchun Mini App tugmasini bosing:", True)

    cb = update.get("callback_query")
    if cb and cb.get("id") and BOT_TOKEN:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                await client.post(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/answerCallbackQuery",
                    json={"callback_query_id": cb["id"]},
                )
        except httpx.HTTPError:
            pass
    return JSONResponse({"ok": True})


@app.get("/api/state")
async def get_state() -> Dict[str, Any]:
    return {
        "ok": True,
        "orders": ORDERS_DB,
        "staff": STAFF_DB,
        "places": PLACES_DB,
        "waiter_fee_per_guest": WAITER_FEE_PER_GUEST,
    }


@app.post("/api/staff")
async def sync_staff(request: Request) -> JSONResponse:
    global STAFF_DB, WAITER_FEE_PER_GUEST
    try:
        body = await request.json()
    except Exception:
        body = {}

    if isinstance(body.get("staff"), list):
        STAFF_DB = body["staff"]
    if "waiter_fee_per_guest" in body:
        WAITER_FEE_PER_GUEST = max(0, int(body["waiter_fee_per_guest"] or 0))

    return JSONResponse({
        "ok": True,
        "staff": STAFF_DB,
        "waiter_fee_per_guest": WAITER_FEE_PER_GUEST,
    })


@app.post("/api/places/sync")
async def sync_places(request: Request) -> JSONResponse:
    global PLACES_DB
    try:
        body = await request.json()
    except Exception:
        body = {}

    if isinstance(body.get("places"), list):
        PLACES_DB = body["places"]

    return JSONResponse({"ok": True, "places": PLACES_DB})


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
    total = int(data.get("total", 0) or 0)
    guests = int(data.get("guests", 0) or 0)
    waiter_id = data.get("waiter_id")
    waiter_name = data.get("waiter_name", "")
    waiter_fee = int(data.get("waiter_fee", 0) or 0)

    order = {
        "id": ORDER_COUNTER,
        "chat_id": chat_id,
        "status": status,
        "total": total,
        "guests": guests,
        "waiter_id": waiter_id,
        "waiter_name": waiter_name,
        "waiter_fee": waiter_fee,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "payload": data,
    }
    ORDERS_DB.insert(0, order)

    if chat_id:
        await send_tg(
            int(chat_id),
            f"Buyurtma #{ORDER_COUNTER} qabul qilindi!\nJoy: {data.get('order_type', '-')}\nJami: {total:,} so‘m\nHolati: {status}".replace(",", " "),
            False,
        )
    return JSONResponse({"ok": True, "order": order, "orders": ORDERS_DB})


@app.post("/api/orders/{order_id}/status")
async def update_status(order_id: int, request: Request) -> JSONResponse:
    global ORDERS_DB
    try:
        body = await request.json()
    except Exception:
        body = {}

    new_status = (body.get("status") or "").strip()
    if not new_status:
        return JSONResponse({"ok": False, "error": "Holat yo‘q"}, status_code=400)

    if new_status == "Bekor qilindi":
        target = next((o for o in ORDERS_DB if o["id"] == order_id), None)
        if not target:
            return JSONResponse({"ok": False, "error": "Topilmadi"}, status_code=404)
        chat_id = target.get("chat_id")
        ORDERS_DB = [o for o in ORDERS_DB if o["id"] != order_id]
        if chat_id:
            await send_tg(int(chat_id), f"Buyurtma #{order_id} bekor qilindi va hisob-kitobdan o‘chirildi.", False)
        return JSONResponse({"ok": True, "deleted_id": order_id, "orders": ORDERS_DB})

    for order in ORDERS_DB:
        if order["id"] == order_id:
            order["status"] = new_status
            if isinstance(order.get("payload"), dict):
                order["payload"]["status"] = new_status
            if order.get("chat_id"):
                await send_tg(int(order["chat_id"]), f"Buyurtma #{order_id} holati: {new_status}", False)
            return JSONResponse({"ok": True, "order": order, "orders": ORDERS_DB})

    return JSONResponse({"ok": False, "error": "Topilmadi"}, status_code=404)