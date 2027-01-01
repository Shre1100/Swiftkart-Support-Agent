"""Thin wrapper around the Groq API: pacing, retries, and an on-disk cache."""
import hashlib
import json
import random
import threading
import time
from pathlib import Path

RETRYABLE_STATUS = {429, 500, 502, 503, 504}
RETRYABLE_NAMES = {"RateLimitError", "APIConnectionError", "APITimeoutError", "InternalServerError"}


class LLMCache:
    """Append-only JSON-lines file: {key: reply}. Same prompt + same model -> no API call."""

    def __init__(self, directory: Path | None):
        self._lock = threading.Lock()
        self._data: dict[str, str] = {}
        self._path = None
        if directory is not None:
            directory.mkdir(parents=True, exist_ok=True)
            self._path = directory / "cache.jsonl"
            if self._path.exists():
                for line in self._path.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        item = json.loads(line)
                        self._data[item["key"]] = item["reply"]

    def get(self, key: str) -> str | None:
        return self._data.get(key)

    def set(self, key: str, reply: str) -> None:
        with self._lock:
            self._data[key] = reply
            if self._path is not None:
                with open(self._path, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"key": key, "reply": reply}) + "\n")


def _is_retryable(exc: Exception) -> bool:
    return getattr(exc, "status_code", None) in RETRYABLE_STATUS or type(exc).__name__ in RETRYABLE_NAMES


def _retry_after(exc: Exception) -> float | None:
    """Seconds the server asks us to wait (the 'retry-after' header), if it sent one."""
    headers = getattr(getattr(exc, "response", None), "headers", None) or {}
    try:
        return float(headers.get("retry-after"))
    except (TypeError, ValueError):
        return None


class GroqLLM:
    def __init__(self, api_key: str, model: str, cache: LLMCache | None = None, client=None,
                 max_retries: int = 5, sleep=time.sleep, clock=time.monotonic,
                 reasoning_effort: str | None = None, max_tokens: int = 800,
                 min_interval: float = 0.0, json_mode: bool = True, max_wait: float = 90.0,
                 tool_choice: str = "auto"):
        if client is None:
            from groq import Groq  # imported here so tests do not need the package
            client = Groq(api_key=api_key)
        self.client, self.model, self.cache = client, model, cache
        self.max_retries, self._sleep, self._clock = max_retries, sleep, clock
        self.reasoning_effort, self.max_tokens = reasoning_effort or None, max_tokens
        self.min_interval, self.json_mode, self.max_wait = min_interval, json_mode, max_wait
        self.tool_choice = tool_choice or "auto"
        self._rate_lock, self._last_call = threading.Lock(), float("-inf")

    def _key(self, payload) -> str:
        if isinstance(payload, list):              # plain message list (complete())
            payload = {"messages": payload}
        blob = json.dumps({"model": self.model, **payload}, sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()

    def _throttle(self) -> None:
        """Keep at least min_interval seconds between real API calls (free-tier requests/minute)."""
        if not self.min_interval:
            return
        with self._rate_lock:
            wait = self._last_call + self.min_interval - self._clock()
            if wait > 0:
                self._sleep(wait)
            self._last_call = self._clock()

    def _params(self, messages: list[dict]) -> dict:
        params = dict(model=self.model, messages=messages, temperature=0, max_tokens=self.max_tokens)
        if self.json_mode:
            params["response_format"] = {"type": "json_object"}
        if self.reasoning_effort:
            params["reasoning_effort"] = self.reasoning_effort
        return params

    def _request(self, params: dict):
        """One API call with pacing, retries and backoff."""
        for attempt in range(self.max_retries + 1):
            self._throttle()
            try:
                return self.client.chat.completions.create(**params)
            except Exception as exc:  # noqa: BLE001
                if not _is_retryable(exc) or attempt == self.max_retries:
                    raise
                delay = _retry_after(exc) or min(2 ** attempt * 2, 30) + random.random()
                if delay > self.max_wait:      # e.g. the daily limit: waiting here would hang for hours
                    raise
                self._sleep(delay)
        raise RuntimeError("unreachable")

    def complete(self, messages: list[dict]) -> str:
        key = self._key(messages)
        if self.cache and (hit := self.cache.get(key)) is not None:
            return hit
        resp = self._request(self._params(messages))
        reply = resp.choices[0].message.content or ""
        if self.cache:
            self.cache.set(key, reply)
        return reply

    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        """Tool calling. Returns {'content': str, 'tool_calls': [{'id', 'name', 'arguments': '<json str>'}]}."""
        key = self._key({"messages": messages, "tools": tools, "tool_choice": self.tool_choice})
        if self.cache and (hit := self.cache.get(key)) is not None:
            return json.loads(hit)
        params = dict(model=self.model, messages=messages, tools=tools, tool_choice=self.tool_choice,
                      temperature=0, max_tokens=self.max_tokens)      # JSON mode cannot be combined with tools
        if self.reasoning_effort:
            params["reasoning_effort"] = self.reasoning_effort
        msg = self._request(params).choices[0].message
        calls = [{"id": tc.id, "name": tc.function.name, "arguments": tc.function.arguments or "{}"}
                 for tc in (getattr(msg, "tool_calls", None) or [])]
        out = {"content": msg.content or "", "tool_calls": calls}
        if self.cache:
            self.cache.set(key, json.dumps(out))
        return out


def default_llm() -> GroqLLM:
    """Build the LLM client from your .env settings."""
    from app.config import settings
    return GroqLLM(settings.groq_api_key, settings.groq_model, LLMCache(settings.cache_dir),
                   reasoning_effort=settings.groq_reasoning_effort, max_tokens=settings.groq_max_tokens,
                   min_interval=settings.groq_min_interval, json_mode=settings.groq_json_mode,
                   tool_choice=settings.groq_tool_choice)
