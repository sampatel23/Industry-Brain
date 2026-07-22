"""
Industry Brain API — FastAPI application entrypoint.

Wires routers, initializes database connections (Neo4j lifespan),
and configures middleware.
"""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.graph.neo4j_client import init_driver, close_driver
from app.routers import analytics, detect, graph, ingest, query, workspace

# ── Logging ──────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)


# ── Lifespan (startup / shutdown) ────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage async resources that need startup/shutdown."""
    await init_driver()   # Neo4j connection
    yield
    await close_driver()  # Graceful shutdown


# ── App ──────────────────────────────────────────────────────────

app = FastAPI(
    title="Industry Brain API",
    description="Multi-tenant AI platform for industrial knowledge intelligence.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten before demo if time allows
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ──────────────────────────────────────────────────────

app.include_router(workspace.router, prefix="/workspace", tags=["workspace"])
app.include_router(ingest.router, prefix="/ingest", tags=["ingest"])
app.include_router(query.router, prefix="/query", tags=["query"])
app.include_router(detect.router, prefix="/detect", tags=["detect"])
app.include_router(analytics.router, prefix="/analytics", tags=["analytics"])
app.include_router(graph.router, prefix="/graph", tags=["graph"])


# ── Health ───────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok"}
