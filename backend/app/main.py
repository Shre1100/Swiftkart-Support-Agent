from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import models  # noqa: F401  (registers tables on Base)
from app.db import Base, engine
from app.mock_api import orders as mock_orders
from app.routers import chat, classify, escalations, ingest, policy, tickets


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    # Later phases: build the Chroma index here
    yield


app = FastAPI(title="SwiftKart Support Agent", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],  # add your Vercel URL when you deploy
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ingest.router)
app.include_router(tickets.router)
app.include_router(classify.router)
app.include_router(policy.router)
app.include_router(chat.router)
app.include_router(escalations.router)
app.include_router(mock_orders.router)


@app.get("/health")
def health():
    return {"status": "ok"}
