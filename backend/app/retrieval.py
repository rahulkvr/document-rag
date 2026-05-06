from dataclasses import dataclass
from uuid import UUID

from .db import connect


@dataclass(frozen=True)
class RetrievedChunk:
    id: str
    document_id: str
    document_name: str
    page_start: int
    page_end: int
    paragraph_ids: list[str]
    chunk_text: str
    rank: float


def retrieve_chunks(question: str, document_ids: list[str], limit: int = 8) -> list[RetrievedChunk]:
    """Retrieve the top-ranked chunks for a question within selected documents."""

    uuid_ids = [UUID(document_id) for document_id in document_ids]

    with connect() as conn:
        exact_rows = conn.execute(
            """
            WITH search AS (
              SELECT websearch_to_tsquery('english', %s) AS query
            )
            SELECT
              chunks.id,
              chunks.document_id,
              documents.filename,
              chunks.page_start,
              chunks.page_end,
              chunks.paragraph_ids,
              chunks.chunk_text,
              ts_rank_cd(chunks.search_vector, search.query) AS rank
            FROM chunks
            JOIN documents ON documents.id = chunks.document_id
            CROSS JOIN search
            WHERE chunks.document_id = ANY(%s::uuid[])
              AND chunks.search_vector @@ search.query
            ORDER BY rank DESC, chunks.page_start ASC
            LIMIT %s
            """,
            (question, uuid_ids, limit),
        ).fetchall()

    return [map_chunk(row) for row in exact_rows]


def map_chunk(row: dict) -> RetrievedChunk:
    return RetrievedChunk(
        id=str(row["id"]),
        document_id=str(row["document_id"]),
        document_name=row["filename"],
        page_start=row["page_start"],
        page_end=row["page_end"],
        paragraph_ids=[str(value) for value in row["paragraph_ids"]],
        chunk_text=row["chunk_text"],
        rank=float(row["rank"]),
    )
