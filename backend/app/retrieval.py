from dataclasses import dataclass, replace
from uuid import UUID

from .config import get_settings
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


def retrieve_chunks(
    question: str,
    document_ids: list[str],
    query_embedding: list[float],
    limit: int | None = None,
) -> list[RetrievedChunk]:
    """Retrieve chunks with full-text search, vector search, and RRF merging."""

    settings = get_settings()
    result_limit = limit or settings.retrieval_result_limit
    uuid_ids = [UUID(document_id) for document_id in document_ids]
    candidate_limit = max(
        result_limit * settings.retrieval_candidate_multiplier,
        settings.retrieval_min_candidates,
    )

    with connect() as conn:
        lexical_rows = conn.execute(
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
            (question, uuid_ids, candidate_limit),
        ).fetchall()

        query_vector = vector_literal(query_embedding)
        vector_rows = conn.execute(
            """
            WITH query AS (
              SELECT %s::vector AS embedding
            )
            SELECT
              chunks.id,
              chunks.document_id,
              documents.filename,
              chunks.page_start,
              chunks.page_end,
              chunks.paragraph_ids,
              chunks.chunk_text,
              1 - (chunks.embedding <=> query.embedding) AS rank
            FROM chunks
            JOIN documents ON documents.id = chunks.document_id
            CROSS JOIN query
            WHERE chunks.document_id = ANY(%s::uuid[])
              AND chunks.embedding IS NOT NULL
            ORDER BY chunks.embedding <=> query.embedding ASC, chunks.page_start ASC
            LIMIT %s
            """,
            (query_vector, uuid_ids, candidate_limit),
        ).fetchall()

    return reciprocal_rank_fusion(
        [
            [map_chunk(row) for row in lexical_rows],
            [map_chunk(row) for row in vector_rows],
        ],
        result_limit,
        settings.retrieval_rrf_rank_constant,
    )


def reciprocal_rank_fusion(
    result_lists: list[list[RetrievedChunk]],
    limit: int,
    rank_constant: int,
) -> list[RetrievedChunk]:
    """Merge ranked lexical and vector result lists without trusting raw score scales."""

    chunks_by_id: dict[str, RetrievedChunk] = {}
    scores: dict[str, float] = {}

    for result_list in result_lists:
        for rank_index, chunk in enumerate(result_list):
            chunks_by_id.setdefault(chunk.id, chunk)
            scores[chunk.id] = scores.get(chunk.id, 0.0) + 1 / (rank_constant + rank_index + 1)

    ranked_ids = sorted(scores, key=lambda chunk_id: (-scores[chunk_id], chunks_by_id[chunk_id].page_start))
    return [replace(chunks_by_id[chunk_id], rank=scores[chunk_id]) for chunk_id in ranked_ids[:limit]]


def vector_literal(values: list[float]) -> str:
    """Format a Python vector for pgvector query parameters."""

    return "[" + ",".join(str(value) for value in values) + "]"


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
