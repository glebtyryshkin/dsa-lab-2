import asyncio
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from telemetry import log, created, active, monitor, metrics

app = FastAPI()
app.middleware("http")(monitor)
app.get("/metrics")(metrics)
prices = {"espresso": 150, "cappuccino": 220, "tea": 120}
orders = {}


class Order(BaseModel):
    drink: Literal["espresso", "cappuccino", "tea"]
    quantity: int = Field(strict=True, ge=1, le=10)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/orders", status_code=201)
async def create(data: Order):
    uid = str(uuid4())
    total = prices[data.drink] * data.quantity
    await asyncio.sleep(0.2)
    orders[uid] = {
        "id": uid, **data.model_dump(),
        "total": total, "status": "in_progress"
    }
    created.labels(data.drink).inc()
    active.inc()
    log.info("order_created", extra={"order_id": uid})
    return orders[uid]


@app.post("/orders/{order_id}/complete")
async def complete(order_id: str):
    order = orders.get(order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    if order["status"] == "completed":
        raise HTTPException(409, "Already completed")
    order["status"] = "completed"
    active.dec()
    log.info("order_completed", extra={"order_id": order_id})
    return order
