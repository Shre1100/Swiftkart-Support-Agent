import os
from pathlib import Path

# Tests use a throwaway SQLite file, never your Postgres data.
os.environ["DATABASE_URL"] = "sqlite:///./test.sqlite3"
_db = Path("test.sqlite3")
if _db.exists():
    _db.unlink()


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def clean_db():
    """Every test starts with empty tables, so tests cannot affect each other."""
    from app import models  # noqa: F401
    from app.db import Base, engine
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
