"""Ingest data/tickets_raw.csv. Run from backend/:  python -m scripts.run_ingest"""
import json

import pandas as pd

from app.config import settings
from app.db import Base, SessionLocal, engine
from app.ingest.service import ingest_rows


def main():
    Base.metadata.create_all(bind=engine)
    rows = pd.read_csv(settings.data_dir / "tickets_raw.csv", dtype=str, keep_default_na=False).to_dict("records")
    with SessionLocal() as db:
        report = ingest_rows(db, rows)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
