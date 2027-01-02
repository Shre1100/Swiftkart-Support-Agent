import os
from pathlib import Path

from dotenv import load_dotenv

# backend/app/config.py -> parents[2] is the project root
ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


class Settings:
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    # Model names change. Check the Groq console for a current model that supports JSON output.
    groq_model: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
    llm_concurrency: int = int(os.getenv("LLM_CONCURRENCY", "1"))   # keep low on the free tier
    # gpt-oss models always "reason"; "low" keeps answers fast and cheap. Leave empty for other models.
    groq_reasoning_effort: str = os.getenv("GROQ_REASONING_EFFORT", "")
    groq_max_tokens: int = int(os.getenv("GROQ_MAX_TOKENS", "800"))     # reasoning tokens count too
    groq_min_interval: float = float(os.getenv("GROQ_MIN_INTERVAL", "0"))  # seconds between API calls
    # "auto": the model may answer in plain text. "required": it must always call a tool (fewer wasted calls).
    groq_tool_choice: str = os.getenv("GROQ_TOOL_CHOICE", "auto")
    groq_json_mode: bool = os.getenv("GROQ_JSON_MODE", "1") == "1"        # set 0 if the model rejects it
    database_url: str = os.getenv(
        "DATABASE_URL", "postgresql://swiftkart:change_me@localhost:5432/swiftkart"
    )
    data_dir: Path = ROOT / "data"
    # Where the agent finds the (mock) order system. Run uvicorn on another port? Change this in .env.
    order_api_url: str = os.getenv("ORDER_API_URL", "http://127.0.0.1:8000/mock/orders")
    mock_latency_max: float = float(os.getenv("MOCK_LATENCY_MAX", "1.5"))     # seconds
    mock_failure_rate: float = float(os.getenv("MOCK_FAILURE_RATE", "0.07"))  # share of calls that fail
    # The pretend company's "today". Must match TODAY in data/generate/make_orders.py (2026-12-01).
    simulated_today: str = os.getenv("SIMULATED_TODAY", "2026-12-01")
    # Numbers from data/policy.md. Change them here if you change the policy.
    refund_limit: float = float(os.getenv("REFUND_LIMIT", "5000"))            # section 5.3
    damage_window_hours: int = int(os.getenv("DAMAGE_WINDOW_HOURS", "48"))    # section 4.1
    repeat_window_days: int = int(os.getenv("REPEAT_WINDOW_DAYS", "7"))       # section 9.1
    policy_path: Path = ROOT / "data" / "policy.md"
    chroma_dir: Path = ROOT / "chroma_db"
    # Small, fast, English-first embedding model that runs on CPU through ONNX (no PyTorch needed).
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
    cache_dir: Path = ROOT / ".llm_cache"


settings = Settings()
