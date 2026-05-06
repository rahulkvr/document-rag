import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    gemini_api_key: str | None
    gemini_model: str
    gemini_embedding_model: str
    gemini_embedding_dimensions: int
    document_embedding_task: str
    query_embedding_task: str
    chunk_target_tokens: int
    chunk_hard_token_cap: int
    chunk_overlap_tokens: int
    retrieval_result_limit: int
    retrieval_candidate_multiplier: int
    retrieval_min_candidates: int
    retrieval_rrf_rank_constant: int
    use_vertexai: bool
    google_cloud_project: str | None
    google_cloud_location: str
    upload_dir: str
    allowed_origins: list[str]


def get_settings() -> Settings:
    """Read environment variables and return the API settings object."""

    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL is required.")

    origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:5174")
    chunk_hard_token_cap = parse_int_env("CHUNK_HARD_TOKEN_CAP", 1200)
    chunk_overlap_tokens = parse_int_env("CHUNK_OVERLAP_TOKENS", 100, minimum=0)
    if chunk_overlap_tokens >= chunk_hard_token_cap:
        raise RuntimeError("CHUNK_OVERLAP_TOKENS must be smaller than CHUNK_HARD_TOKEN_CAP.")

    return Settings(
        database_url=database_url,
        gemini_api_key=os.getenv("GEMINI_API_KEY"),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.1-pro-preview"),
        gemini_embedding_model=os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"),
        gemini_embedding_dimensions=parse_int_env("GEMINI_EMBEDDING_DIMENSIONS", 768),
        document_embedding_task=parse_str_env("DOCUMENT_EMBEDDING_TASK", "RETRIEVAL_DOCUMENT"),
        query_embedding_task=parse_str_env("QUERY_EMBEDDING_TASK", "RETRIEVAL_QUERY"),
        chunk_target_tokens=parse_int_env("CHUNK_TARGET_TOKENS", 900),
        chunk_hard_token_cap=chunk_hard_token_cap,
        chunk_overlap_tokens=chunk_overlap_tokens,
        retrieval_result_limit=parse_int_env("RETRIEVAL_RESULT_LIMIT", 8),
        retrieval_candidate_multiplier=parse_int_env("RETRIEVAL_CANDIDATE_MULTIPLIER", 5),
        retrieval_min_candidates=parse_int_env("RETRIEVAL_MIN_CANDIDATES", 50),
        retrieval_rrf_rank_constant=parse_int_env("RETRIEVAL_RRF_RANK_CONSTANT", 60),
        use_vertexai=os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "").lower() in {"1", "true", "yes"},
        google_cloud_project=os.getenv("GOOGLE_CLOUD_PROJECT"),
        google_cloud_location=os.getenv("GOOGLE_CLOUD_LOCATION", "global"),
        upload_dir=os.getenv("UPLOAD_DIR", "/app/data/uploads"),
        allowed_origins=[origin.strip() for origin in origins.split(",") if origin.strip()],
    )


def parse_int_env(name: str, default: int, minimum: int = 1) -> int:
    """Parse an integer environment variable with a lower bound."""

    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default

    try:
        parsed = int(value)
    except ValueError as error:
        raise RuntimeError(f"{name} must be an integer.") from error

    if parsed < minimum:
        raise RuntimeError(f"{name} must be at least {minimum}.")

    return parsed


def parse_str_env(name: str, default: str) -> str:
    """Read a string environment variable, falling back when it is blank."""

    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip()
