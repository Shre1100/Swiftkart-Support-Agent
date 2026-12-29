import os
from pathlib import Path

from dotenv import load_dotenv

# backend/app/config.py -> parents[2] is the project root
ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


class Settings:
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    database_url: str = os.getenv(
        "DATABASE_URL", "postgresql://swiftkart:change_me@localhost:5432/swiftkart"
    )
    data_dir: Path = ROOT / "data"


settings = Settings()
