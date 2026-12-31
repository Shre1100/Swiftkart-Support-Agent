import httpx
import pytest

from app.agent.order_client import HTTPOrderSource, OrderSystemError

URL = "http://orders.test/mock/orders"


def source(handler, retries=1):
    return HTTPOrderSource(URL, retries=retries, client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_found_and_not_found():
    def handler(req):
        return httpx.Response(200, json={"order_id": "SK-100001"}) if req.url.path.endswith("SK-100001") \
            else httpx.Response(404)
    s = source(handler)
    assert s.get("SK-100001") == {"order_id": "SK-100001"}
    assert s.get("SK-100002") is None


def test_one_server_error_is_retried_and_succeeds():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(500) if len(calls) == 1 else httpx.Response(200, json={"ok": 1})
    assert source(handler).get("SK-100001") == {"ok": 1} and len(calls) == 2


def test_two_server_errors_raise_order_system_error():
    with pytest.raises(OrderSystemError):
        source(lambda req: httpx.Response(503)).get("SK-100001")


def test_timeout_and_connection_errors_raise_order_system_error():
    def boom(req):
        raise httpx.ConnectTimeout("slow")
    with pytest.raises(OrderSystemError):
        source(boom).get("SK-100001")


def test_db_order_source_reads_orders_and_handles_missing():
    from app.agent.order_client import DBOrderSource
    from app.db import SessionLocal
    from app.models import Order
    with SessionLocal() as db:
        db.add(Order(order_id="SK-100001", customer_name="X", city="Lucknow", status="lost",
                     expected_date="2026-11-01", last_scan_location="Delhi Hub",
                     last_scan_time="2026-11-02 10:00", amount=999.0, payment_mode="prepaid"))
        db.commit()
    src = DBOrderSource(SessionLocal)
    assert src.get("sk-100001")["status"] == "lost" and "customer_name" not in src.get("SK-100001")
    assert src.get("SK-999999") is None
