"""
Supabase client — uses service-role key so server-side ingestion
and retrieval bypass RLS. The frontend uses the anon key with RLS
enforced; this is the server-side counterpart.
"""

from functools import lru_cache

from supabase import Client, create_client

from app.config import get_settings


@lru_cache()
def get_supabase() -> Client:
    settings = get_settings()
    return create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_KEY)
