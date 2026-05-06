from google.genai import types

from .config import get_settings
from .errors import UserError
from .gemini import build_client


async def embed_text(text: str, task_type: str) -> list[float]:
    """Embed one text value with the configured Gemini embedding model."""

    settings = get_settings()
    response = await build_client().aio.models.embed_content(
        model=settings.gemini_embedding_model,
        contents=text,
        config=types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=settings.gemini_embedding_dimensions,
        ),
    )

    if not response.embeddings or not response.embeddings[0].values:
        raise UserError("The embedding model returned an empty response.")

    return [float(value) for value in response.embeddings[0].values]


async def embed_texts(texts: list[str], task_type: str) -> list[list[float]]:
    """Embed multiple texts in one request while preserving one vector per chunk."""

    if not texts:
        return []

    settings = get_settings()
    response = await build_client().aio.models.embed_content(
        model=settings.gemini_embedding_model,
        contents=texts,
        config=types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=settings.gemini_embedding_dimensions,
        ),
    )

    if not response.embeddings:
        raise UserError("The embedding model returned an empty response.")

    embeddings: list[list[float]] = []
    for embedding in response.embeddings:
        if not embedding.values:
            raise UserError("The embedding model returned an empty vector.")
        embeddings.append([float(value) for value in embedding.values])

    return embeddings
