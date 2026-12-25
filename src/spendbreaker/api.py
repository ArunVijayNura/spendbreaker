"""HTTP API: agents ask here before they change a budget.

    uvicorn spendbreaker.api:create_app --factory
"""

from __future__ import annotations

import os
import secrets
from threading import Lock
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from spendbreaker.guard import Guard, Hour, Policy
from spendbreaker.simulate import CAMPAIGNS


class HourIn(BaseModel):
    spend: float = Field(ge=0, allow_inf_nan=False)
    clicks: int = Field(ge=0)
    reported: int = Field(ge=0, description="Conversions the ad platform claims")
    orders: int = Field(ge=0, description="Real orders from your own database")


class ChangeIn(BaseModel):
    campaign: str
    budget: float = Field(ge=0, allow_inf_nan=False, description="Daily budget being asked for")


class OverrideIn(ChangeIn):
    person: str = Field(min_length=2, max_length=80)
    reason: str = Field(min_length=10, max_length=500)


def create_app(guard: Guard | None = None, agent_key: str | None = None, admin_key: str | None = None) -> FastAPI:
    guard = guard or Guard({n: c.budget for n, c in CAMPAIGNS.items()}, Policy())
    agent_key, admin_key = agent_key or os.environ["SPENDBREAKER_AGENT_KEY"], admin_key or os.environ["SPENDBREAKER_ADMIN_KEY"]
    if agent_key == admin_key:
        raise ValueError("the agent and admin keys must differ, or an agent could override its own guard")
    app = FastAPI(title="SpendBreaker", version="1.0.0")
    lock, log = Lock(), []

    def needs(*keys: str):
        def check(x_api_key: Annotated[str, Header()] = "") -> None:
            if not any(secrets.compare_digest(x_api_key.encode(), k.encode()) for k in keys):
                raise HTTPException(401, "Missing or wrong API key")
        return Depends(check)

    def known(name: str) -> str:
        if name not in guard.campaigns:
            raise HTTPException(404, f"Unknown campaign {name!r}")
        return name

    @app.post("/v1/changes", dependencies=[needs(agent_key, admin_key)])
    def change(body: ChangeIn) -> dict:
        with lock:
            d = guard.request(known(body.campaign), body.budget)
            entry = {"hour": guard.hour, "campaign": body.campaign, "asked": body.budget, "status": d.status.value,
                     "budget": round(d.budget, 2), "reason": d.reason}
            log.append(entry)
            return entry

    @app.post("/v1/hours", dependencies=[needs(admin_key)])
    def hours(body: dict[str, HourIn]) -> dict:
        with lock:
            for name in body:
                known(name)
            try:
                guard.record_hour({n: Hour(**h.model_dump()) for n, h in body.items()})
            except ValueError as err:
                raise HTTPException(422, str(err)) from err
            return _status()

    @app.post("/v1/override", dependencies=[needs(admin_key)])
    def override(body: OverrideIn) -> dict:
        with lock:
            guard.override(known(body.campaign), body.budget)
            entry = {"hour": guard.hour, "campaign": body.campaign, "asked": body.budget, "status": "override",
                     "budget": body.budget, "reason": f"{body.person}: {body.reason}"}
            log.append(entry)
            return entry

    def _status() -> dict:
        return {"hour": guard.hour, "spent": round(guard.spent, 2),
                "campaigns": {n: {"budget": round(c.budget, 2), "health": c.health.value} for n, c in guard.campaigns.items()}}

    @app.get("/v1/status", dependencies=[needs(agent_key, admin_key)])
    def status() -> dict:
        with lock:
            return _status()

    @app.get("/v1/log", dependencies=[needs(admin_key)])
    def audit() -> list[dict]:
        with lock:
            return list(log)

    return app
