"""Classify one cleaned ticket with the LLM. Validates output, repairs once, then falls back."""
import json
import re
from dataclasses import dataclass

from app.agent.prompts import CLASSIFY_SYSTEM
from app.schemas import Classification

MAX_TEXT = 2000


@dataclass
class ClassifyResult:
    classification: Classification
    raw: str
    attempts: int
    fallback: bool
    api_error: bool = False     # the API itself failed (limit, outage): do NOT treat as a real answer


def build_messages(text: str) -> list[dict]:
    text = text[:MAX_TEXT]
    return [
        {"role": "system", "content": CLASSIFY_SYSTEM},
        {"role": "user", "content": f'Customer message:\n"""\n{text}\n"""\nReturn the JSON now.'},
    ]


def parse_output(raw: str) -> Classification:
    """Raises ValueError (including JSON and pydantic validation errors) on any problem."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object found in the reply")
    return Classification.model_validate(json.loads(text[start:end + 1]))


def _fallback(why: str) -> Classification:
    return Classification(category="other", urgency="medium", sentiment="neutral", needs_human=True,
                          confidence=0.0, reason=f"fallback: {why}"[:300])


def classify_ticket(llm, text: str) -> ClassifyResult:
    messages = build_messages(text)
    raw, error = "", ""
    for attempt in (1, 2):                      # first try, then ONE repair attempt
        try:
            raw = llm.complete(messages)
        except Exception as exc:  # noqa: BLE001  (API down, rate limit after all retries...)
            return ClassifyResult(_fallback(f"LLM call failed ({type(exc).__name__})"), raw, attempt, True,
                                  api_error=True)
        try:
            return ClassifyResult(parse_output(raw), raw, attempt, False)
        except ValueError as exc:
            error = str(exc).replace("\n", " ")[:300]
            messages = build_messages(text) + [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": f"That reply was invalid: {error}. Return ONLY a JSON object "
                                            "with the required keys and allowed values."},
            ]
    return ClassifyResult(_fallback("invalid model output"), raw, 2, True)
