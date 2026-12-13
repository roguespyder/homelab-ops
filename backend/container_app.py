"""Single-process packaged service. A missing secret prevents startup."""

import re
from pathlib import Path

from fastapi import HTTPException
from pydantic import SecretStr

from app.core.config import Settings
from app.main import create_app


def packaged():
    token = Path("/run/secrets/api_token").read_text().strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{32,128}", token):
        raise RuntimeError("Invalid API secret")
    settings = Settings(
        _env_file=None,
        api_token=SecretStr(token),
        database_path=Path("/data/inventory.sqlite"),
        demo_database_path=Path("/data/demo.sqlite"),
    )
    app = create_app(settings)

    @app.get("/ready")
    async def ready():
        try:
            await app.state.discovery.store.transact(lambda repo: repo.summary())
        except Exception:
            raise HTTPException(503, "Unavailable") from None
        return {"ready": True}

    return app


app = packaged()
