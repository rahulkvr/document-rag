from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import UploadFile
from fastapi.concurrency import run_in_threadpool
from psycopg.types.json import Jsonb

from .chunking import BlockRecord, build_chunks, build_paragraphs
from .config import get_settings
from .db import connect, transaction
from .errors import UserError
from .gemini import generate_answer
from .models import AnswerResult, Citation, DocumentSummary
from .parser import parse_pdf
from .retrieval import retrieve_chunks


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

            for chunk in chunks:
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
                      section_path,
                      token_count,
                      bbox_rects
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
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

    chunks = await run_in_threadpool(retrieve_chunks, trimmed, document_ids, 8)
    if not chunks:
        raise UserError("No indexed text is available for the selected documents.")

    model_answer = await generate_answer(trimmed, chunks)
    chunk_by_id = {chunk.id: chunk for chunk in chunks}
    citations: list[Citation] = []

    for model_citation in model_answer.citations:
        chunk = chunk_by_id.get(model_citation.chunkId)
        if chunk is None:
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

    if not citations:
        raise UserError("The model did not return citations for its answer.")

    await run_in_threadpool(persist_answer, trimmed, document_ids, model_answer.answer, citations)

    return AnswerResult(answer=model_answer.answer, citations=citations, retrievedCount=len(chunks))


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
