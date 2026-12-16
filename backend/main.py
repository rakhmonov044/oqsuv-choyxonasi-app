import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
STATE_FILE = os.getenv("STATE_FILE", "/tmp/oqsuv_state.json")
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS",
        "https://rakhmonov044.github.io,http://localhost:3000,http://127.0.0.1:5500",
    ).split(",")
    if origin.strip()
]

STATUS_LABELS_UZ = {
    "NEW": "Yangi",
    "ACCEPTED": "Qabul qilindi",
    "PREPARING": "Tayyorlanmoqda",
    "READY": "Tayyor bo‘ldi",
    "ON_THE_WAY": "Yo‘lda",
    "DELIVERED": "Yetkazildi",
    "CANCELLED": "Bekor qilindi",
    "REJECTED": "Rad etildi",
}

app = FastAPI(title="O’qchi Oqsuv Choyxonasi — SMART OSHXONA API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def load_state() -> Dict[str, Any]:
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "first_admin_id": None,
        "users": {},
        "orders": {},
        "idempotency": {},
    }


def save_state(state: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(STATE_FILE) or ".", exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


async def send_telegram_message(chat_id: int | str, text: str) -> bool:
    if not BOT_TOKEN or not chat_id:
        return False
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {"chat_id": chat_id, "text": text}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json=payload)
            return resp.status_code == 200
    except httpx.HTTPError:
        return False


class OrderItemIn(BaseModel):
    dishId: str
    name: str
    portion: str = "Standart"
    extras: List[str] = Field(default_factory=list)
    unitPrice: int = Field(ge=0)
    unitCost: int = Field(default=0, ge=0)
    qty: int = Field(ge=1)


class OrderCreateIn(BaseModel):
    init_data: str = ""
    telegram_id: Optional[int] = None
    phone: str = Field(min_length=5)
    address: str = ""
    delivery_type: str = "DELIVERY"
    payment_method: str = "CASH"
    note: str = ""
    items: List[OrderItemIn] = Field(min_length=1)


class StatusUpdateIn(BaseModel):
    status: str
    admin_telegram_id: Optional[int] = None


class NotifyIn(BaseModel):
    telegram_id: int
    order_id: str
    status: str
    message: str


@app.get("/health")
async def health_check() -> Dict[str, Any]:
    state = load_state()
    return {
        "ok": True,
        "restaurant": "O’qchi Oqsuv Choyxonasi",
        "first_admin_id": state.get("first_admin_id"),
    }


@app.post("/api/v1/telegram/webhook")
async def telegram_webhook(update: Dict[str, Any]) -> Dict[str, Any]:
    state = load_state()
    message = update.get("message") or {}
    text = (message.get("text") or "").strip()
    from_user = message.get("from") or {}
    tg_id = from_user.get("id")

    if not tg_id:
        return {"ok": True}

    tg_id_str = str(tg_id)
    state["users"][tg_id_str] = {
        "id": tg_id,
        "first_name": from_user.get("first_name", ""),
        "username": from_user.get("username", ""),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    if text.startswith("/start"):
        is_first_admin = False
        if state.get("first_admin_id") is None:
            state["first_admin_id"] = tg_id
            is_first_admin = True
        save_state(state)

        if is_first_admin or state.get("first_admin_id") == tg_id:
            await send_telegram_message(
                tg_id,
                "❄️ Assalomu alaykum! Siz O’qchi Oqsuv Choyxonasi tizimida BIRINCHI ADMIN sifatida qayd etildingiz.\n"
                "Menyu tugmasi orqali Mini App ni ochib, taom/ichimlik rasmlarini va buyurtmalarni boshqarishingiz mumkin.",
            )
        else:
            await send_telegram_message(
                tg_id,
                "❄️ Assalomu alaykum! O’qchi Oqsuv Choyxonasiga xush kelibsiz.\n"
                "Issiq taom va choy buyurtma berish uchun pastdagi menyu tugmasini bosing.",
            )
        return {"ok": True}

    save_state(state)
    return {"ok": True}


@app.post("/api/v1/orders")
async def create_order(
    payload: OrderCreateIn,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
) -> Dict[str, Any]:
    state = load_state()

    if idempotency_key and idempotency_key in state["idempotency"]:
        return state["idempotency"][idempotency_key]

    total_amount = sum(item.unitPrice * item.qty for item in payload.items)
    total_cogs = sum(item.unitCost * item.qty for item in payload.items)
    order_id = f"OQ-{int(datetime.now(timezone.utc).timestamp()) % 100000:05d}"

    order_record = {
        "order_id": order_id,
        "telegram_id": payload.telegram_id,
        "phone": payload.phone,
        "address": payload.address,
        "delivery_type": payload.delivery_type,
        "payment_method": payload.payment_method,
        "note": payload.note,
        "status": "NEW",
        "total": total_amount,
        "cogs": total_cogs,
        "items": [item.model_dump() for item in payload.items],
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    state["orders"][order_id] = order_record

    result = {
        "ok": True,
        "order_id": order_id,
        "status": "NEW",
        "total": total_amount,
        "cogs": total_cogs,
    }

    if idempotency_key:
        state["idempotency"][idempotency_key] = result

    save_state(state)

    if payload.telegram_id:
        await send_telegram_message(
            payload.telegram_id,
            f"✅ Buyurtmangiz qabul qilindi!\n"
            f"Raqami: #{order_id}\n"
            f"Holati: Yangi\n"
            f"Jami summa: {total_amount:,} so‘m".replace(",", " "),
        )

    first_admin_id = state.get("first_admin_id")
    if first_admin_id and first_admin_id != payload.telegram_id:
        await send_telegram_message(
            first_admin_id,
            f"🔔 Yangi buyurtma #{order_id}\n"
            f"Tel: {payload.phone}\n"
            f"Manzil: {payload.address or 'Ko‘rsatilmagan'}\n"
            f"Summa: {total_amount:,} so‘m".replace(",", " "),
        )

    return result


@app.patch("/api/v1/orders/{order_id}/status")
async def update_order_status(order_id: str, body: StatusUpdateIn) -> Dict[str, Any]:
    state = load_state()
    order = state["orders"].get(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Buyurtma topilmadi")

    if body.status not in STATUS_LABELS_UZ:
        raise HTTPException(status_code=400, detail="Noto‘g‘ri holat")

    first_admin_id = state.get("first_admin_id")
    if first_admin_id is not None and body.admin_telegram_id != first_admin_id:
        raise HTTPException(status_code=403, detail="Faqat birinchi admin holatni o‘zgartira oladi")

    order["status"] = body.status
    save_state(state)

    if order.get("telegram_id"):
        uz_status = STATUS_LABELS_UZ[body.status]
        await send_telegram_message(
            order["telegram_id"],
            f"❄️ O’qchi Oqsuv Choyxonasi\n"
            f"Buyurtma #{order_id} holati o‘zgardi: {uz_status}\n"
            f"Summa: {int(order.get('total', 0)):,} so‘m".replace(",", " "),
        )

    return {"ok": True, "order_id": order_id, "status": body.status}


@app.post("/api/v1/notifications/telegram")
async def notify_user(body: NotifyIn) -> Dict[str, Any]:
    sent = await send_telegram_message(body.telegram_id, body.message)
    return {"ok": True, "sent": sent}