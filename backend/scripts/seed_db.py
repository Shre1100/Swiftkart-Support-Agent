"""Load data/orders.csv into the database. Run from backend/: python -m scripts.seed_db"""
import pandas as pd

from app.config import settings
from app.db import Base, SessionLocal, engine
from app.models import Order


def main():
    Base.metadata.create_all(bind=engine)
    df = pd.read_csv(settings.data_dir / "orders.csv")
    with SessionLocal() as db:
        existing = {o for (o,) in db.query(Order.order_id).all()}
        new = [Order(**row) for row in df.to_dict("records") if row["order_id"] not in existing]
        db.add_all(new)
        db.commit()
    print(f"Inserted {len(new)} orders ({len(existing)} already present).")


if __name__ == "__main__":
    main()
