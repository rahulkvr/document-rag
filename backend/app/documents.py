from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import UploadFile
from fastapi.concurrency import run_in_threadpool
from psycopg.types.json import Jsonb

from .chunking import BlockRecord, build_chunks, build_paragraphs
from .config import get_settings
from .db import connect, transaction
from .embeddings import (
    DOCUMENT_EMBEDDING_TASK,
    QUERY_EMBEDDING_TASK,
    embed_text,
    embed_texts,
)
from .errors import UserError
from .gemini import generate_answer
from .models import AnswerResult, Citation, DocumentSummary
from .parser import parse_pdf
from .retrieval import retrieve_chunks, vector_literal


def list_documents() -> list[DocumentSummary]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT
              documents.id,
              documents.filename,
              documents.status,
              documents.error,
              documents.page_count,
              count(chunks.id)::integer AS chunk_count,
              documents.created_at
            FROM documents
            LEFT JOIN chunks ON chunks.document_id = documents.id
            GROUP BY documents.id
            ORDER BY documents.created_at DESC
            """
        ).fetchall()

    return [map_document(row) for row in rows]


def delete_document(document_id: str) -> None:
    """Delete an indexed document, its derived rows, and the uploaded PDF file."""

    try:
        uuid_document_id = UUID(document_id)
    except ValueError as error:
        raise UserError("Document was not found.") from error

    with transaction() as conn:
        deleted = conn.execute(
            """
            DELETE FROM documents
            WHERE id = %s
            RETURNING id
            """,
            (uuid_document_id,),
        ).fetchone()

        if deleted is None:
            raise UserError("Document was not found.")

        conn.execute(
            """
            DELETE FROM messages
            WHERE document_ids && %s::uuid[]
            """,
            ([uuid_document_id],),
        )

    file_path = Path(get_settings().upload_dir) / f"{document_id}.pdf"
    file_path.unlink(missing_ok=True)


async def ingest_pdf(file: UploadFile) -> DocumentSummary:
    """Store an uploaded PDF, parse it, chunk it, and persist indexed source metadata."""

    filename = file.filename or "uploaded.pdf"
    if not filename.lower().endswith(".pdf"):
        raise UserError("Only PDF files can be uploaded.")

    content = await file.read()
    if not content:
        raise UserError("The uploaded PDF is empty.")

    document_id = str(uuid4())
    content_hash = sha256(content).hexdigest()
    upload_dir = Path(get_settings().upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_path = upload_dir / f"{document_id}.pdf"
    file_path.write_bytes(content)

    with connect() as conn:
        conn.execute(
            """
            INSERT INTO documents (id, filename, mime_type, size_bytes, content_hash, status)
            VALUES (%s, %s, %s, %s, %s, 'parsing')
            """,
            (UUID(document_id), filename, file.content_type or "application/pdf", len(content), content_hash),
        )
        conn.commit()

    try:
        parsed = await run_in_threadpool(parse_pdf, file_path)
        blocks = [
            BlockRecord(
                id=str(uuid4()),
                page_number=block["page_number"],
                block_index=block["block_index"],
                block_type=block["block_type"],
                text=block["text"],
                bbox=block["bbox"],
            )
            for block in parsed["blocks"]
        ]
        paragraphs = build_paragraphs(document_id, blocks)
        chunks = build_chunks(document_id, paragraphs)

        if not chunks:
            raise UserError("No selectable text was found in this PDF.")

        embeddings = await embed_texts([chunk.embedding_text for chunk in chunks], DOCUMENT_EMBEDDING_TASK)
        if len(embeddings) != len(chunks):
            raise UserError("The embedding model returned an unexpected number of vectors.")

        with transaction() as conn:
            for page in parsed["pages"]:
                conn.execute(
                    """
                    INSERT INTO pages (id, document_id, page_number, width, height, text)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (
                        uuid4(),
                        UUID(document_id),
                        page["page_number"],
                        page["width"],
                        page["height"],
                        page["text"],
                    ),
                )

            for block in blocks:
                conn.execute(
                    """
                    INSERT INTO blocks (id, document_id, page_number, block_index, block_type, text, bbox)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        UUID(block.id),
                        UUID(document_id),
                        block.page_number,
                        block.block_index,
                        block.block_type,
                        block.text,
                        Jsonb(block.bbox),
                    ),
                )

            for paragraph in paragraphs:
                conn.execute(
                    """
                    INSERT INTO paragraphs (id, document_id, page_start, page_end, text, block_ids, bbox_rects)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        UUID(paragraph.id),
                        UUID(document_id),
                        paragraph.page_start,
                        paragraph.page_end,
                        paragraph.text,
                        [UUID(value) for value in paragraph.block_ids],
                        Jsonb(paragraph.bbox_rects),
                    ),
                )

            for chunk, embedding in zip(chunks, embeddings, strict=True):
                conn.execute(
                    """
                    INSERT INTO chunks (
                      id,
                      document_id,
                      page_start,
                      page_end,
                      paragraph_ids,
                      block_ids,
                      chunk_text,
                      embedding_text,
                      embedding,
                      section_path,
                      token_count,
                      bbox_rects
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::vector, %s, %s, %s)
                    """,
                    (
                        UUID(chunk.id),
                        UUID(document_id),
                        chunk.page_start,
                        chunk.page_end,
                        [UUID(value) for value in chunk.paragraph_ids],
                        [UUID(value) for value in chunk.block_ids],
                        chunk.chunk_text,
                        chunk.embedding_text,
                        vector_literal(embedding),
                        chunk.section_path,
                        chunk.token_count,
                        Jsonb(chunk.bbox_rects),
                    ),
                )

            conn.execute(
                """
                UPDATE documents
                SET status = 'ready', page_count = %s, error = NULL
                WHERE id = %s
                """,
                (parsed["page_count"], UUID(document_id)),
            )
    except Exception as error:
        with connect() as conn:
            conn.execute(
                """
                UPDATE documents
                SET status = 'failed', error = %s
                WHERE id = %s
                """,
                (str(error), UUID(document_id)),
            )
            conn.commit()
        raise

    for document in list_documents():
        if document.id == document_id:
            return document

    raise RuntimeError("Uploaded document could not be loaded.")


async def answer_question(question: str, document_ids: list[str]) -> AnswerResult:
    """Answer a question using retrieved chunks from the selected ready documents."""

    trimmed = question.strip()
    if not trimmed:
        raise UserError("Enter a question.")

    if not document_ids:
        raise UserError("Select at least one ready document.")

    history = await run_in_threadpool(load_recent_messages, document_ids, 4)
    retrieval_query = build_retrieval_query(trimmed, history)
    await run_in_threadpool(ensure_documents_have_embeddings, document_ids)
    query_embedding = await embed_text(retrieval_query, QUERY_EMBEDDING_TASK)

    chunks = await run_in_threadpool(retrieve_chunks, retrieval_query, document_ids, query_embedding, 8)
    if not chunks:
        raise UserError("No indexed text is available for the selected documents.")

    model_answer = await generate_answer(trimmed, chunks, history)
    chunk_by_id = {chunk.id: chunk for chunk in chunks}
    citations: list[Citation] = []
    invalid_citation_ids: list[str] = []

    for model_citation in model_answer.citations:
        chunk = chunk_by_id.get(model_citation.chunkId)
        if chunk is None:
            invalid_citation_ids.append(model_citation.chunkId)
            continue

        citations.append(
            Citation(
                chunkId=chunk.id,
                documentId=chunk.document_id,
                documentName=chunk.document_name,
                pageStart=chunk.page_start,
                pageEnd=chunk.page_end,
                excerpt=excerpt(chunk.chunk_text),
                rationale=model_citation.rationale or "Retrieved supporting passage.",
            )
        )

    if invalid_citation_ids:
        invalid_list = ", ".join(invalid_citation_ids)
        raise UserError(f"The model returned citations outside the retrieved context: {invalid_list}.")

    if not citations:
        raise UserError("The model did not return citations for its answer.")

    await run_in_threadpool(persist_answer, trimmed, document_ids, model_answer.answer, citations)

    return AnswerResult(answer=model_answer.answer, citations=citations, retrievedCount=len(chunks))


def load_recent_messages(document_ids: list[str], limit: int) -> list[dict]:
    """Load recent messages for lightweight follow-up context."""

    uuid_document_ids = [UUID(value) for value in document_ids]

    with connect() as conn:
        rows = conn.execute(
            """
            SELECT role, content
            FROM messages
            WHERE document_ids && %s::uuid[]
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (uuid_document_ids, limit),
        ).fetchall()

    return list(reversed(rows))


def build_retrieval_query(question: str, history: list[dict]) -> str:
    """Blend recent conversation context into short follow-up retrieval queries."""

    if not history:
        return question

    history_text = "\n".join(f"{message['role']}: {message['content'][:500]}" for message in history)
    return f"{history_text}\ncurrent question: {question}"


def ensure_documents_have_embeddings(document_ids: list[str]) -> None:
    """Fail clearly when selected documents were indexed before Tier 2 embeddings."""

    uuid_document_ids = [UUID(value) for value in document_ids]

    with connect() as conn:
        missing_count = conn.execute(
            """
            SELECT count(*)::integer AS count
            FROM chunks
            WHERE document_id = ANY(%s::uuid[])
              AND embedding IS NULL
            """,
            (uuid_document_ids,),
        ).fetchone()["count"]

    if missing_count > 0:
        raise UserError(
            "Selected documents were indexed before embeddings were enabled. "
            "Re-upload them to use hybrid retrieval."
        )


def persist_answer(question: str, document_ids: list[str], answer: str, citations: list[Citation]) -> None:
    """Persist the user question, model answer, and validated citations."""

    uuid_document_ids = [UUID(value) for value in document_ids]

    with transaction() as conn:
        conn.execute(
            """
            INSERT INTO messages (id, role, content, document_ids)
            VALUES (%s, 'user', %s, %s)
            """,
            (uuid4(), question, uuid_document_ids),
        )

        answer_id = uuid4()
        conn.execute(
            """
            INSERT INTO messages (id, role, content, document_ids)
            VALUES (%s, 'assistant', %s, %s)
            """,
            (answer_id, answer, uuid_document_ids),
        )

        for citation in citations:
            conn.execute(
                """
                INSERT INTO citations (id, message_id, chunk_id, document_id, page_start, page_end, excerpt, rationale)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    uuid4(),
                    answer_id,
                    UUID(citation.chunkId),
                    UUID(citation.documentId),
                    citation.pageStart,
                    citation.pageEnd,
                    citation.excerpt,
                    citation.rationale,
                ),
            )


def map_document(row: dict) -> DocumentSummary:
    return DocumentSummary(
        id=str(row["id"]),
        filename=row["filename"],
        status=row["status"],
        error=row["error"],
        pageCount=row["page_count"],
        chunkCount=row["chunk_count"],
        createdAt=row["created_at"].isoformat(),
    )


def excerpt(text: str) -> str:
    return f"{text[:497]}..." if len(text) > 500 else text
