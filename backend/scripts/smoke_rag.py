"""First real retrieval run (downloads the embedding model once, ~130 MB).
Run from backend/:   python -m scripts.smoke_rag          (retrieval only, no Groq calls)
                     python -m scripts.smoke_rag --answer (also asks the LLM to answer the first question)
"""
import sys

from app.config import settings
from app.rag.embedder import FastEmbedder
from app.rag.retrieve import make_retriever

QUESTIONS = [
    "How long do refunds take for prepaid orders?",
    "mera parcel abhi tak nahi aaya, kab tak milega?",
    "The delivery guy charged me 300 rupees extra for my COD order",
    "Do you ship internationally to Dubai?",          # NOT covered by the policy
]

print("Loading embedding model:", settings.embedding_model, "(first run downloads it)")
retriever = make_retriever(settings.policy_path, FastEmbedder(settings.embedding_model), "section")
for q in QUESTIONS:
    print(f"\nQ: {q}")
    for h in retriever.search(q, k=3):
        print(f"   {h.score:.2f}  Section {h.label}: {h.title}")

if "--answer" in sys.argv:
    from app.llm import default_llm
    from app.rag.answer import answer_question
    q = QUESTIONS[0]
    r = answer_question(default_llm(), q, retriever.search(q, k=4))
    print(f"\nANSWER to {q!r}\n  {r.answer}\n  covered={r.covered} citations={r.citations} "
          f"attempts={r.attempts} fallback={r.fallback}")
