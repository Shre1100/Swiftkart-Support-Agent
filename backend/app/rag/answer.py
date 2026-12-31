"""Answer a customer question from retrieved policy excerpts, with citations that are checked."""
import json
import re
from dataclasses import dataclass, field

from app.agent.answer_prompt import ANSWER_SYSTEM
from app.rag.retrieve import Hit
from app.schemas import PolicyAnswer

HANDOFF = "I'm passing this to a human agent who can help you properly."


@dataclass
class AnswerResult:
    answer: str
    covered: bool
    citations: list[str]
    hits: list[Hit]
    attempts: int
    fallback: bool = False
    api_error: bool = False
    problems: list[str] = field(default_factory=list)


def build_messages(question: str, hits: list[Hit]) -> list[dict]:
    excerpts = "\n\n".join(f"[{h.label}] {h.text}" for h in hits) or "(no excerpts found)"
    return [{"role": "system", "content": ANSWER_SYSTEM},
            {"role": "user", "content": f"Policy excerpts:\n{excerpts}\n\nCustomer message:\n\"\"\"\n"
                                        f"{question[:2000]}\n\"\"\"\nReturn the JSON now."}]


def _norm(label: str) -> str:
    return re.sub(r"^section\s*", "", label.strip().strip("[]"), flags=re.I)


def parse_and_check(raw: str, hits: list[Hit]) -> PolicyAnswer:
    """Raises ValueError for bad JSON, wrong shape, missing or made-up citations."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object found in the reply")
    ans = PolicyAnswer.model_validate(json.loads(text[start:end + 1]))
    ans.citations = [_norm(c) for c in ans.citations]
    allowed = {h.label for h in hits}
    unknown = [c for c in ans.citations if c not in allowed]
    if unknown:
        raise ValueError(f"citations {unknown} were not among the provided excerpts {sorted(allowed)}")
    if ans.covered and not ans.citations:
        raise ValueError("covered is true but there are no citations")
    if not ans.answer.strip():
        raise ValueError("empty answer")
    return ans


def answer_question(llm, question: str, hits: list[Hit]) -> AnswerResult:
    messages = build_messages(question, hits)
    raw, problems = "", []
    for attempt in (1, 2):
        try:
            raw = llm.complete(messages)
        except Exception as exc:  # noqa: BLE001
            return AnswerResult(HANDOFF, False, [], hits, attempt, True, True,
                                problems + [f"LLM call failed ({type(exc).__name__})"])
        try:
            a = parse_and_check(raw, hits)
            return AnswerResult(a.answer, a.covered, a.citations if a.covered else [], hits, attempt)
        except ValueError as exc:
            problems.append(str(exc).replace("\n", " ")[:300])
            messages = build_messages(question, hits) + [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": f"That reply was invalid: {problems[-1]}. Return ONLY a JSON object "
                                            "with keys answer, covered, citations, citing only the given labels."}]
    return AnswerResult(HANDOFF, False, [], hits, 2, True, False, problems)
