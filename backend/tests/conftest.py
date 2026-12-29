import os
from pathlib import Path

# Tests use a throwaway SQLite file, never your Postgres data.
os.environ["DATABASE_URL"] = "sqlite:///./test.sqlite3"
_db = Path("test.sqlite3")
if _db.exists():
    _db.unlink()
