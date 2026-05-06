from google.genai import types

from .config import get_settings
from .errors import UserError
from .gemini import build_client


DOCUMENT_EMBEDDING_TASK = "RETRIEVAL_DOCUMENT"
QUERY_EMBEDDING_TASK = "RETRIEVAL_QUERY"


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
    """Embed texts sequentially so each chunk receives its own vector."""

    return [await embed_text(text, task_type) for text in texts]
