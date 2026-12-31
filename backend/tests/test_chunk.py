import pytest

from app.config import settings
from app.rag.chunk import chunk_policy, load_chunks

MINI = """# Title

*note line that must be ignored*

## Section 1: Alpha

1.1 First rule.
1.2 Second rule with bullets:
- bullet one
- bullet two

## Section 2: Beta

2.1 Only rule.
"""


def test_section_mode_makes_one_chunk_per_section():
    chunks = chunk_policy(MINI, "section")
    assert [c.label for c in chunks] == ["1", "2"]
    assert "1.1 First rule." in chunks[0].text and "Section 1: Alpha" in chunks[0].text
    assert "ignored" not in chunks[0].text


def test_clause_mode_makes_one_chunk_per_clause_and_keeps_bullets():
    chunks = chunk_policy(MINI, "clause")
    assert [c.label for c in chunks] == ["1.1", "1.2", "2.1"]
    assert chunks[1].section_id == "1" and chunks[1].clause_id == "1.2"
    assert "- bullet one" in chunks[1].text and "- bullet two" in chunks[1].text
    assert "Section 1 (Alpha), clause 1.2" in chunks[1].text      # context travels with the chunk


def test_bad_mode_is_rejected():
    with pytest.raises(ValueError):
        chunk_policy(MINI, "paragraph")


def test_real_policy_structure():
    sections = load_chunks(settings.policy_path, "section")
    clauses = load_chunks(settings.policy_path, "clause")
    assert [c.label for c in sections] == [str(i) for i in range(1, 10)]
    assert len(clauses) >= 30
    assert len({c.label for c in clauses}) == len(clauses)          # labels are unique
    nine_one = next(c for c in clauses if c.label == "9.1")
    assert "consumer court" in nine_one.text and "refunds above Rs. 5,000" in nine_one.text
