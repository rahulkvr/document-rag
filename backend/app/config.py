import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    gemini_api_key: str | None
    gemini_model: str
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

    return Settings(
        database_url=database_url,
        gemini_api_key=os.getenv("GEMINI_API_KEY"),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        use_vertexai=os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "").lower() in {"1", "true", "yes"},
        google_cloud_project=os.getenv("GOOGLE_CLOUD_PROJECT"),
        google_cloud_location=os.getenv("GOOGLE_CLOUD_LOCATION", "global"),
        upload_dir=os.getenv("UPLOAD_DIR", "/app/data/uploads"),
        allowed_origins=[origin.strip() for origin in origins.split(",") if origin.strip()],
    )
