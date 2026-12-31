"""A pretend courier order system. It is slow and flaky ON PURPOSE, like real client systems,
so the agent has to cope with timeouts and errors."""
import random
import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import Order

router = APIRouter(prefix="/mock/orders", tags=["mock order system"])

FIELDS = ("order_id", "city", "status", "expected_date", "last_scan_location", "last_scan_time",
          "payment_mode", "amount")


@router.get("/{order_id}")
def get_order(order_id: str, db: Session = Depends(get_db)):
    if settings.mock_latency_max > 0:
        time.sleep(random.uniform(min(0.2, settings.mock_latency_max), settings.mock_latency_max))
    if random.random() < settings.mock_failure_rate:
        raise HTTPException(500, "upstream error (simulated)")
    order = db.get(Order, order_id.upper())
    if order is None:
        raise HTTPException(404, "order not found")
    return {f: getattr(order, f) for f in FIELDS}      # customer name is deliberately not exposed
