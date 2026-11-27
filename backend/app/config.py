"""
Centralized configuration — loads from .env, validates types,
exposes a cached singleton via get_settings().
"""

from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """All env vars the backend needs. Pydantic validates types on startup."""

    # --- Supabase ---
    SUPABASE_URL: str
    SUPABASE_SERVICE_KEY: str  # service-role key (bypasses RLS for server-side ops)

    # --- Neo4j ---
    NEO4J_URI: str
    NEO4J_USER: str = "neo4j"
    NEO4J_PASSWORD: str

    # --- Gemini ---
    GEMINI_API_KEY: str
    EMBEDDING_MODEL: str = "models/gemini-embedding-2"
    EMBEDDING_DIMENSIONS: int = 3072
    LLM_MODEL: str = "gemini-flash-lite-latest"
    LLM_TEMPERATURE: float = 0.2

    # --- RAG tuning ---
    SIMILARITY_FLOOR: float = 0.72
    VECTOR_MATCH_COUNT: int = 8
    SAFETY_BOOST_MATCH_COUNT: int = 4
    VERIFICATION_SIMILARITY_THRESHOLD: float = 0.65
    CHUNK_SOFT_LIMIT: int = 500   # tokens (approximate via char/4)
    CHUNK_HARD_LIMIT: int = 800
    EMBEDDING_BATCH_SIZE: int = 50

    # --- P&ID Computer Vision ---
    PID_DETECTOR: str = "fasterrcnn"  # "fasterrcnn" | "yolo"
    FRCNN_CONFIDENCE: float = 0.75
    YOLO_CONFIDENCE: float = 0.25
    PID_PDF_RENDER_DPI: int = 200
    ASSOCIATION_MAX_DISTANCE: float = 3.0       # normalized by symbol diagonal
    ASSOCIATION_MIN_SCORE: float = 0.35         # minimum candidate score to accept
    ASSOCIATION_AMBIGUITY_MARGIN: float = 0.12  # top-2 gap below this -> ambiguous

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


@lru_cache()
def get_settings() -> Settings:
    return Settings()
