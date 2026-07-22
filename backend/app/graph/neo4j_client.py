"""
Neo4j async driver lifecycle and query helper.

Usage in FastAPI lifespan:
    async with neo4j_lifespan(app):
        yield

Usage in services:
    records = await run_query("MATCH (a:Asset ...) RETURN a", {"tag": "PMP-101"})
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from neo4j import AsyncGraphDatabase, AsyncDriver

from app.config import get_settings

logger = logging.getLogger(__name__)

_driver: AsyncDriver | None = None


async def init_driver() -> None:
    """Create the async Neo4j driver. Called once at app startup."""
    global _driver
    settings = get_settings()
    _driver = AsyncGraphDatabase.driver(
        settings.NEO4J_URI,
        auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
        max_connection_lifetime=30 * 60,
        keep_alive=True,
    )
    # Verify connectivity immediately so startup fails fast on bad creds.
    await _driver.verify_connectivity()
    logger.info("Neo4j driver connected to %s", settings.NEO4J_URI)


async def close_driver() -> None:
    """Close the driver. Called once at app shutdown."""
    global _driver
    if _driver is not None:
        await _driver.close()
        _driver = None
        logger.info("Neo4j driver closed.")


def get_driver() -> AsyncDriver:
    """Return the active driver instance. Raises if not initialized."""
    if _driver is None:
        raise RuntimeError("Neo4j driver not initialized — call init_driver() first.")
    return _driver


async def _do_query(tx, query: str, params: dict) -> list[dict[str, Any]]:
    result = await tx.run(query, params)
    return await result.data()


async def run_query(
    query: str,
    params: dict[str, Any] | None = None,
    *,
    database: str | None = None,
) -> list[dict[str, Any]]:
    """
    Execute a Cypher query and return all result records as dicts.

    Uses execute_write for automatic retries on SessionExpired or
    Transient connection drops from Neo4j Aura.
    """
    driver = get_driver()
    async with driver.session(database=database) as session:
        return await session.execute_write(_do_query, query, params or {})
