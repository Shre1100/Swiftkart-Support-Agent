from fastapi.testclient import TestClient

from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import Order


def seed():
    with SessionLocal() as db:
        db.add(Order(order_id="SK-100001", customer_name="Secret Name", city="Lucknow", status="delayed",
                     expected_date="2026-11-25", last_scan_location="Delhi Hub",
                     last_scan_time="2026-11-22 10:00", amount=1299.0, payment_mode="COD"))
        db.commit()


def test_returns_order_without_customer_name(monkeypatch):
    monkeypatch.setattr(settings, "mock_latency_max", 0)
    monkeypatch.setattr(settings, "mock_failure_rate", 0)
    seed()
    with TestClient(app) as client:
        body = client.get("/mock/orders/sk-100001").json()      # lowercase id still works
        assert body["status"] == "delayed" and body["payment_mode"] == "COD"
        assert "customer_name" not in body
        assert client.get("/mock/orders/SK-999999").status_code == 404


def test_simulated_failures(monkeypatch):
    monkeypatch.setattr(settings, "mock_latency_max", 0)
    monkeypatch.setattr(settings, "mock_failure_rate", 1.0)
    seed()
    with TestClient(app) as client:
        assert client.get("/mock/orders/SK-100001").status_code == 500
