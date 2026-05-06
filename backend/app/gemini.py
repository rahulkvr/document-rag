from functools import cache

from pydantic import BaseModel, Field, ValidationError

from google import genai

from .config import get_settings
from .errors import UserError
from .retrieval import RetrievedChunk


class ModelCitation(BaseModel):
    chunkId: str = Field(description="A chunk_id from the supplied context.")
    pageNumber: int | None = None
    rationale: str | None = None


class GeminiAnswer(BaseModel):
    answer: str
    citations: list[ModelCitation] = Field(default_factory=list)


async def generate_answer(
    question: str,
    chunks: list[RetrievedChunk],
    history: list[dict] | None = None,
) -> GeminiAnswer:
    """Call Gemini asynchronously and validate its JSON response."""

    settings = get_settings()
    client = build_client()
    response = await client.aio.models.generate_content(
        model=settings.gemini_model,
        contents=build_prompt(question, chunks, history or []),
        config={
            "response_mime_type": "application/json",
            "response_json_schema": GeminiAnswer.model_json_schema(),
        },
    )

    if not response.text:
        raise UserError("The model returned an empty response.")

    try:
        return GeminiAnswer.model_validate_json(response.text)
    except ValidationError as error:
        raise UserError("The model returned an invalid structured response.") from error


@cache
def build_client():
    """Build and cache a Gemini client for API-key or Vertex AI mode."""

    settings = get_settings()

    if settings.use_vertexai:
        if not settings.google_cloud_project:
            raise UserError("GOOGLE_CLOUD_PROJECT is required when GOOGLE_GENAI_USE_VERTEXAI is set.")

        return genai.Client(
            vertexai=True,
            project=settings.google_cloud_project,
            location=settings.google_cloud_location,
        )

    if not settings.gemini_api_key:
        raise UserError("GEMINI_API_KEY is required to ask questions.")

    return genai.Client(api_key=settings.gemini_api_key)


def build_prompt(question: str, chunks: list[RetrievedChunk], history: list[dict]) -> str:
    """Build the grounded QA prompt from the user question and retrieved chunks."""

    context = "\n\n---\n\n".join(format_chunk(index, chunk) for index, chunk in enumerate(chunks))
    conversation = format_history(history)

    return f"""
Answer the user's question using only the document context below.
If the answer is not present in the context, say that the uploaded documents do not contain enough information.
Return JSON only. Each citation must use a chunk_id from the provided context.

Recent conversation:
{conversation}

Question:
{question}

Document context:
{context}
""".strip()


def format_chunk(index: int, chunk: RetrievedChunk) -> str:
    """Format one retrieved chunk with citation identifiers for the model prompt."""

    page_label = f"page {chunk.page_start}" if chunk.page_start == chunk.page_end else f"pages {chunk.page_start}-{chunk.page_end}"
    return "\n".join(
        [
            f"Context {index + 1}",
            f"chunk_id: {chunk.id}",
            f"document: {chunk.document_name}",
            f"source: {page_label}",
            chunk.chunk_text,
        ]
    )


def format_history(history: list[dict]) -> str:
    """Format recent persisted messages for follow-up questions without adding source facts."""

    if not history:
        return "No previous messages."

    return "\n".join(f"{message['role']}: {message['content'][:800]}" for message in history)
