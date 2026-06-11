"""FastAPI: POST /v1/arbitrate, batch mode, retrieval, critic analytics."""

from __future__ import annotations

import os

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .service import ArbitrationService


class ArbitrateRequest(BaseModel):
    output: str
    prompt: str = ""


class BatchRequest(BaseModel):
    items: list[ArbitrateRequest]


def create_app(service: ArbitrationService | None = None) -> FastAPI:
    app = FastAPI(title="Arbitration", version="0.1.0")
    service = service or ArbitrationService(
        db_path=os.getenv("DB_PATH", "data/arbitration.db"))

    @app.post("/v1/arbitrate")
    async def arbitrate(req: ArbitrateRequest):
        verdict = await service.arbitrate(req.output, req.prompt)
        return verdict.model_dump()

    @app.post("/v1/arbitrate/batch")
    async def arbitrate_batch(req: BatchRequest):
        results = []
        for item in req.items:
            verdict = await service.arbitrate(item.output, item.prompt)
            results.append({
                "arbitration_id": verdict.arbitration_id,
                "excerpt": item.output[:80],
                "status": verdict.status.value,
                "overall_score": verdict.overall_score,
                "issues": len(verdict.confirmed_issues),
                "confidence": verdict.confidence,
            })
        return {"results": results}

    @app.get("/v1/arbitrations")
    def list_all():
        return service.list_all()

    @app.get("/v1/arbitrations/{arbitration_id}")
    def get_one(arbitration_id: str):
        verdict = service.get(arbitration_id)
        if verdict is None:
            raise HTTPException(404, "arbitrage inconnu")
        return verdict.model_dump()

    @app.get("/v1/analytics")
    def analytics():
        return service.analytics()

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app() if os.getenv("ARBITRATION_AUTOSTART") else None
