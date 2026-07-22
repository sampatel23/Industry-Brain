"""
Gemini wrapper — embeddings and chat completions using google-generativeai.

All calls are instrumented with wall-clock timing so the orchestrator
can log retrieval_time_ms and generation_time_ms to query_logs.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import google.generativeai as genai
from google.generativeai.types import HarmCategory, HarmBlockThreshold
from google.api_core.exceptions import ResourceExhausted, TooManyRequests, RetryError
from tenacity import retry, wait_exponential, stop_after_attempt, retry_if_exception_type

from app.config import get_settings

logger = logging.getLogger(__name__)

_configured = False


def _ensure_configured():
    global _configured
    if not _configured:
        settings = get_settings()
        genai.configure(api_key=settings.GEMINI_API_KEY)
        _configured = True


@dataclass
class TimedResult:
    """Wraps any result with wall-clock elapsed_ms."""
    data: object
    elapsed_ms: int

@retry(
    retry=retry_if_exception_type((ResourceExhausted, TooManyRequests)),
    wait=wait_exponential(multiplier=4, min=10, max=60),
    stop=stop_after_attempt(5)
)
async def _embed_batch_with_retry(model: str, batch: list[str]) -> list[list[float]]:
    response = await genai.embed_content_async(
        model=model,
        content=batch,
        task_type="retrieval_document"
    )
    batch_embeddings = response.get("embedding", [])
    if batch_embeddings and isinstance(batch_embeddings[0], list):
        return batch_embeddings
    return [batch_embeddings] if batch_embeddings else []

async def embed_texts(texts: list[str]) -> TimedResult:
    """
    Embed a list of texts using Gemini's embedding model.

    Batches automatically per EMBEDDING_BATCH_SIZE. Returns a list of
    embedding vectors (list[list[float]]) wrapped in TimedResult.
    """
    _ensure_configured()
    settings = get_settings()
    all_embeddings: list[list[float]] = []

    start = time.perf_counter()

    for i in range(0, len(texts), settings.EMBEDDING_BATCH_SIZE):
        batch = texts[i : i + settings.EMBEDDING_BATCH_SIZE]
        
        batch_embeddings = await _embed_batch_with_retry(settings.EMBEDDING_MODEL, batch)
        all_embeddings.extend(batch_embeddings)

    elapsed_ms = int((time.perf_counter() - start) * 1000)
    logger.debug("Embedded %d texts in %d ms", len(texts), elapsed_ms)
    return TimedResult(data=all_embeddings, elapsed_ms=elapsed_ms)

@retry(
    retry=retry_if_exception_type((ResourceExhausted, TooManyRequests)),
    wait=wait_exponential(multiplier=4, min=10, max=60),
    stop=stop_after_attempt(5)
)
async def chat_completion(
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float | None = None,
    model: str | None = None,
) -> TimedResult:
    """
    Single chat completion call. Returns the assistant message content
    as a string wrapped in TimedResult.
    """
    _ensure_configured()
    settings = get_settings()

    start = time.perf_counter()

    # Gemini model configuration
    genai_model = genai.GenerativeModel(
        model_name=model or settings.LLM_MODEL,
        system_instruction=system_prompt,
        generation_config=genai.GenerationConfig(
            temperature=temperature if temperature is not None else settings.LLM_TEMPERATURE,
        ),
        # Ensure safety settings don't over-block industrial queries
        safety_settings={
            HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_ONLY_HIGH,
        }
    )

    response = await genai_model.generate_content_async(user_prompt)

    content = response.text if response.parts else ""
    elapsed_ms = int((time.perf_counter() - start) * 1000)
    logger.debug(
        "Chat completion (%s) in %d ms, %d chars",
        model or settings.LLM_MODEL,
        elapsed_ms,
        len(content),
    )
    return TimedResult(data=content, elapsed_ms=elapsed_ms)
