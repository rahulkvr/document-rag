# Plan

## Objective

Build a document Q&A app that can ingest multiple PDFs, retrieve page- and paragraph-aware passages, and answer questions with citations traceable to the original source.

## Architecture

- `frontend/`: SvelteKit + TypeScript for the desktop UI.
- `backend/`: FastAPI + Python for upload handling, PDF extraction, chunking, retrieval, Gemini calls, and API validation.
- Docker Compose for local setup: frontend + backend + PostgreSQL/pgvector.
- PostgreSQL stores `documents`, `pages`, `blocks`, `paragraphs`, `chunks`, `messages`, and `citations`.
- Gemini is called through the Google GenAI Python SDK; model names and keys come from backend environment variables.
- PyMuPDF4LLM JSON extraction is the preferred parser because it provides layout-aware text and bounding boxes for later source highlighting.
- The parser sits behind a small backend boundary. Initially it can run synchronously inside the FastAPI container; the same boundary can move to a worker if ingestion becomes slow.
- PDF.js is the planned source viewer for page rendering and highlight overlays.

```env
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-3.1-pro-preview
GEMINI_EMBEDDING_MODEL=gemini-embedding-001
GEMINI_EMBEDDING_DIMENSIONS=768
DOCUMENT_EMBEDDING_TASK=RETRIEVAL_DOCUMENT
QUERY_EMBEDDING_TASK=RETRIEVAL_QUERY
CHUNK_TARGET_TOKENS=900
CHUNK_HARD_TOKEN_CAP=1200
CHUNK_OVERLAP_TOKENS=100
RETRIEVAL_RESULT_LIMIT=8
RETRIEVAL_CANDIDATE_MULTIPLIER=5
RETRIEVAL_MIN_CANDIDATES=50
RETRIEVAL_RRF_RANK_CONSTANT=60
PUBLIC_API_BASE_URL=http://localhost:8000
```

For Vertex AI, add `GOOGLE_GENAI_USE_VERTEXAI=true`, `GOOGLE_CLOUD_PROJECT`, and `GOOGLE_CLOUD_LOCATION=global`. The answer model stays configurable through `GEMINI_MODEL` so cost/latency can be adjusted without code changes.

## Ingestion and Metadata

1. Store the uploaded PDF and create a `document` row with filename, size, hash, page count, and status.
2. Extract per-page layout with PyMuPDF4LLM JSON.
3. Store physical `blocks` with `document_id`, `page_number`, text, block type, reading order, and bounding box.
4. Build logical `paragraphs` from nearby narrative blocks while preserving their source block IDs.
5. Store `chunks` for retrieval with `document_id`, `page_start`, `page_end`, `paragraph_ids`, `block_ids`, `chunk_text`, `embedding_text`, `section_path`, token count, and bounding boxes.

Bounding boxes are stored in page coordinates and can also be normalized to percentages for PDF.js highlighting after zoom/resizing.

## Chunking Strategy

- Chunk around logical paragraphs first, not arbitrary character counts.
- Target chunk size: about 600-900 tokens; hard cap: about 1,200 tokens so chunks stay comfortably under Gemini embedding limits.
- Use 80-120 tokens of overlap only when a paragraph must be split.
- Keep tables, lists, and headings attached to their surrounding context when possible.
- Repeat section headings in `embedding_text` so retrieval has context even when the visible chunk is short.
- Handle obvious page-spanning paragraphs by merging page-end and next-page-start blocks when sentence flow continues, layout is compatible, and the previous block does not end with sentence punctuation.
- Keep normal Tier 1 chunks within one page range; only true page-spanning paragraphs should produce multi-page chunks.
- Keep ambiguous page-boundary cases separate to avoid inventing structure.

This gives two citation layers: logical citation (`paragraph_id` / `chunk_id`) and physical citation (`page_number` + bounding boxes).

## Retrieval Strategy

Tier 1 uses a baseline Postgres lexical retriever over stored chunks:

- create a `tsvector` column from `chunk_text` and `section_path`
- search selected documents with `websearch_to_tsquery`
- rank with Postgres full-text ranking
- return the top chunks with page and paragraph metadata

Tier 2 adds embeddings at ingestion and requires the selected documents to have embeddings:

- embed `embedding_text` with `gemini-embedding-001`
- store vectors in pgvector with `GEMINI_EMBEDDING_DIMENSIONS`
- embed the user question at query time
- run full-text search and vector search separately
- merge both result lists with Reciprocal Rank Fusion
- send only the final top 4-8 chunks to Gemini
- if a selected document was indexed before embeddings existed, return a clear re-upload/re-index error instead of silently falling back to lexical-only retrieval

This hybrid approach keeps exact terms, names, page references, and acronyms searchable while still supporting semantic questions.

## Answer and Citation Strategy

- Gemini receives only retrieved chunks, each with a stable `chunk_id`, document name, page range, paragraph IDs, and excerpt.
- The model must return structured JSON: `answer` plus citations containing `chunk_id`, page number, and cited rationale.
- The server validates that returned `chunk_id`s came from the retrieved context before rendering them.
- Displayed source excerpts come from stored chunk text, not from model-generated quotes.
- If Gemini omits citations or returns unknown chunk IDs, the API returns a clear error instead of inventing fallback citations.

## Tier 1 - Core

- Upload and index one or more text-based PDFs.
- Persist documents, pages, paragraphs, chunks, and citation records so uploads survive restart.
- Extract page numbers, paragraph IDs, source metadata, and bounding boxes where available.
- Build chunks during ingestion around paragraph boundaries; split only oversized paragraphs.
- Handle obvious page-spanning paragraphs by storing one logical paragraph with multiple physical page references; keep ambiguous cases separate.
- Query selected documents with a baseline lexical/full-text retriever over stored chunks.
- Send only top retrieved, page-labeled chunks to Gemini.
- Require structured JSON output: `answer` plus citation chunk IDs.
- Validate citation IDs before display and show document name, page, paragraph, and source excerpt.
- Provide clear loading, parsing, empty-result, and missing-config states.

Done means: `docker compose up` starts the app, PDFs can be uploaded, a question gets an answer, and citations point back to stored source passages.

## Tier 2 - Retrieval Quality

- Embed chunks at ingestion with `gemini-embedding-001`.
- Use hybrid retrieval: Postgres full-text search for exact terms plus pgvector semantic search for meaning.
- Merge keyword and vector results with Reciprocal Rank Fusion.
- Add lightweight conversation history for follow-up questions.
- Return explicit errors when Gemini omits or mislabels citations; do not show unrelated fallback sources.

Done means: retrieval handles both exact document terms and semantic questions, while citations remain tied to stored chunk IDs.

## Tier 3 - Source UX and Production Path

- Render PDF.js source preview with citation highlights from stored bounding boxes.
- Highlight citations spanning multiple pages with one rectangle set per page.
- Add ingestion job status: uploaded, parsing, embedding, ready, failed.
- Improve parsing for tables, lists, headers, and scanned PDFs/OCR.
- Evaluate managed production alternatives: Document AI Layout Parser, Vertex AI RAG Engine, Vertex AI Search, or Vertex AI Ranking API.
