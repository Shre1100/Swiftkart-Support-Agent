"""How the agent talks to the order system, and what happens when that system misbehaves."""
import httpx


class OrderSystemError(Exception):
    """The order system could not be reached or returned a server error, even after a retry."""


class HTTPOrderSource:
    def __init__(self, base_url: str, timeout: float = 5.0, retries: int = 1, client: httpx.Client | None = None):
        self.base_url, self.retries = base_url.rstrip("/"), retries
        self.client = client or httpx.Client(timeout=timeout)

    def get(self, order_id: str) -> dict | None:
        """Returns the order dict, or None if there is no such order. Retries once on failures."""
        last = "unknown error"
        for _ in range(self.retries + 1):
            try:
                r = self.client.get(f"{self.base_url}/{order_id}")
            except httpx.HTTPError as exc:                 # timeout, connection refused...
                last = type(exc).__name__
                continue
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return None
            last = f"HTTP {r.status_code}"
        raise OrderSystemError(last)


class DBOrderSource:
    """Reads orders straight from the database. For scripts and evaluations: no HTTP, no simulated failures."""

    FIELDS = ("order_id", "city", "status", "expected_date", "last_scan_location", "last_scan_time",
              "payment_mode", "amount")

    def __init__(self, session_factory):
        self.session_factory = session_factory

    def get(self, order_id: str) -> dict | None:
        from app.models import Order
        with self.session_factory() as db:
            o = db.get(Order, order_id.upper())
            return None if o is None else {f: getattr(o, f) for f in self.FIELDS}
