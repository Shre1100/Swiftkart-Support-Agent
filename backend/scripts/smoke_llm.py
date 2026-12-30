"""First real Groq call. Run from backend/:  python -m scripts.smoke_llm"""
from app.config import settings
from app.ingest.classify import classify_ticket
from app.llm import GroqLLM

llm = GroqLLM(settings.groq_api_key, settings.groq_model, cache=None,
              reasoning_effort=settings.groq_reasoning_effort, max_tokens=settings.groq_max_tokens,
              min_interval=settings.groq_min_interval, json_mode=settings.groq_json_mode)
print("model:", settings.groq_model, "| reasoning_effort:", settings.groq_reasoning_effort or "-")
for text in ["mera parcel SK-100001 abhi tak nahi aaya", "ok thanks", "Do you ship to Dubai?"]:
    r = classify_ticket(llm, text)
    print(f"\n{text!r}\n  -> {r.classification.model_dump()}\n  attempts={r.attempts} fallback={r.fallback}")
    if r.api_error:
        print("  API ERROR:", r.classification.reason)
