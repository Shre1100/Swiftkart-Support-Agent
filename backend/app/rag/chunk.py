"""Split policy.md into chunks. Splitting follows the document's own structure, not fixed sizes."""
import re
from dataclasses import dataclass
from pathlib import Path

SECTION_RE = re.compile(r"^## Section (\d+): (.+?)\s*$")
CLAUSE_RE = re.compile(r"^(\d+\.\d+)\s+(.*)$")


@dataclass(frozen=True)
class Chunk:
    label: str            # what the LLM cites: "5" (section mode) or "5.3" (clause mode)
    section_id: str       # always the top-level section number: "5"
    clause_id: str        # "5.3" in clause mode, "" in section mode
    title: str
    text: str


def parse_policy(markdown: str) -> list[dict]:
    """-> [{'id': '5', 'title': 'Refunds', 'clauses': [('5.1', 'text...'), ...]}]"""
    sections: list[dict] = []
    for raw in markdown.splitlines():
        line = raw.rstrip()
        if m := SECTION_RE.match(line):
            sections.append({"id": m.group(1), "title": m.group(2), "clauses": []})
        elif not sections or not line.strip():
            continue                                    # title, notes, blank lines before section 1
        elif m := CLAUSE_RE.match(line):
            sections[-1]["clauses"].append([m.group(1), m.group(2)])
        elif sections[-1]["clauses"]:                   # continuation, e.g. the bullets under clause 9.1
            sections[-1]["clauses"][-1][1] += "\n" + line.strip()
    return sections


def chunk_policy(markdown: str, mode: str = "section") -> list[Chunk]:
    """mode='section': one chunk per section. mode='clause': one chunk per numbered clause."""
    if mode not in ("section", "clause"):
        raise ValueError("mode must be 'section' or 'clause'")
    chunks: list[Chunk] = []
    for s in parse_policy(markdown):
        if mode == "section":
            body = "\n".join(f"{cid} {text}" for cid, text in s["clauses"])
            chunks.append(Chunk(s["id"], s["id"], "", s["title"], f"Section {s['id']}: {s['title']}\n{body}"))
        else:
            for cid, text in s["clauses"]:
                chunks.append(Chunk(cid, s["id"], cid, s["title"],
                                    f"Section {s['id']} ({s['title']}), clause {cid}: {text}"))
    return chunks


def load_chunks(path: Path, mode: str = "section") -> list[Chunk]:
    return chunk_policy(path.read_text(encoding="utf-8"), mode)
