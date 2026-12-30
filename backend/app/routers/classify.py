from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.ingest.classify_service import classify_pending
from app.llm import default_llm
from app.models import TicketClean

router = APIRouter(prefix="/classify", tags=["classify"])

_llm = None


def get_llm():
    global _llm
    if _llm is None:
        if not settings.groq_api_key:
            raise HTTPException(503, "GROQ_API_KEY is not set")
        _llm = default_llm()
    return _llm


@router.post("")
def run_classification(limit: int | None = None, db: Session = Depends(get_db), llm=Depends(get_llm)):
    """Classify tickets that have no category yet (duplicates are skipped)."""
    return classify_pending(db, llm, limit=limit, workers=settings.llm_concurrency)


@router.get("/status")
def status(db: Session = Depends(get_db)):
    rows = db.execute(select(TicketClean.category, func.count()).group_by(TicketClean.category)).all()
    return {"by_category": {(c or "unclassified"): n for c, n in rows}}
