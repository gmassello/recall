import importlib
import logging

import sentry_sdk
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sentry_sdk.integrations import DidNotEnable
from sentry_sdk.integrations.logging import LoggingIntegration

from app.api import incidents, memory, tickets
from app.config import settings
from app.mcp import cockroach_client

log = logging.getLogger(__name__)

LLM_INTEGRATIONS = (
    ("anthropic", "AnthropicIntegration"),
    ("google_genai", "GoogleGenAIIntegration"),
)


def _llm_integrations() -> list:
    found = []
    for module, name in LLM_INTEGRATIONS:
        try:
            found.append(
                getattr(importlib.import_module(f"sentry_sdk.integrations.{module}"), name)
            )
        except DidNotEnable:
            pass
    return found


if settings.sentry_dsn:
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.sentry_environment,
        traces_sample_rate=1.0,
        data_collection={"user_info": False},
        integrations=[LoggingIntegration(level=logging.WARNING)],
        disabled_integrations=_llm_integrations(),
    )

app = FastAPI(title="Recall", version="0.1.0")

if not settings.demo_api_key:
    log.warning("DEMO_API_KEY is empty: the protected endpoints are open")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(tickets.router)
app.include_router(incidents.router)
app.include_router(memory.router)


@app.get("/health")
def health(probe: bool = False) -> dict:
    if probe:
        return {"status": "ok", "mcp": cockroach_client.probe()}
    return {"status": "ok"}
