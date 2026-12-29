import csv
import io

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.db import get_db
from app.ingest.service import REQUIRED_COLUMNS, ingest_rows, report_from_db

router = APIRouter(prefix="/ingest", tags=["ingest"])


@router.post("")
async def upload_tickets(file: UploadFile = File(...), db: Session = Depends(get_db)):
    content = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(content))
    missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
    if missing:
        raise HTTPException(400, f"CSV is missing columns: {sorted(missing)}")
    rows = list(reader)
    if not rows or any(not r["ticket_id"] for r in rows):
        raise HTTPException(400, "CSV is empty or has rows without ticket_id")
    return ingest_rows(db, rows)


@router.get("/report")
def cleaning_report(db: Session = Depends(get_db)):
    return report_from_db(db)
