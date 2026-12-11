from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(
    title="RogueSpyder Ops",
    description="Homelab Infrastructure Operations Center",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    return {
        "application": "RogueSpyder Ops",
        "version": "0.1.0",
    }


@app.get("/api/v1/health")
async def health():
    return {
        "status": "healthy",
        "service": "homelab-ops-api",
        "version": "0.1.0",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
