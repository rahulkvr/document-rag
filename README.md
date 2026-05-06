# Document RAG

Desktop document Q&A app for the Pharos Labs take-home task.

The app lets a user upload one or more text-based PDFs, ask questions in a chat UI, and receive Gemini answers backed by validated source citations.

## Stack

- SvelteKit + TypeScript frontend
- FastAPI backend
- PostgreSQL with pgvector
- Gemini 3.1 Pro Preview via the Google GenAI Python SDK
- Gemini Embedding 001 for retrieval vectors
- PyMuPDF/PyMuPDF4LLM PDF extraction
- Docker Compose for local app + database startup

## Architecture

```mermaid
flowchart LR
    User["Desktop user"] --> UI["SvelteKit frontend"]
    UI -->|"Upload PDFs / ask questions"| API["FastAPI backend"]

    API --> Parser["PDF parser<br/>PyMuPDF + PyMuPDF4LLM"]
    Parser --> Chunker["Paragraph-aware chunker<br/>page + bbox metadata"]
    Chunker --> Embedder["Gemini embedding service<br/>gemini-embedding-001"]

    API --> Gemini["Gemini answer model<br/>gemini-3.1-pro-preview"]
    Embedder --> DB[("PostgreSQL + pgvector")]
    Chunker --> DB
    API --> DB

    DB --> Retriever["Hybrid retriever<br/>Postgres FTS + pgvector + RRF"]
    Retriever --> API
    API -->|"Answer + validated citations"| UI
```

Backend responsibilities:

- Store uploaded PDFs and extraction metadata.
- Extract page text, text blocks, bounding boxes, and paragraph-level units.
- Build page-aware chunks and embeddings during ingestion.
- Retrieve only selected-document chunks at question time.
- Validate Gemini citation IDs before returning answers.

Frontend responsibilities:

- Desktop-focused source list and chat UI.
- Multi-PDF upload and document deletion.
- Source selection for multi-document retrieval.
- Chat-style question/answer flow with source excerpts.

Postgres stores:

- `documents`
- `pages`
- `blocks`
- `paragraphs`
- `chunks`
- `messages`
- `citations`

## Run with Docker Compose

1. Copy `.env.example` to `.env`.
2. Set `GEMINI_API_KEY`.
3. Optionally change the model, chunking, embedding, or retrieval knobs in `.env`.
4. Start the stack:

```sh
docker compose up --build
```

Frontend: `http://localhost:5173`

Backend docs: `http://localhost:8000/docs`

Existing PDFs should be re-uploaded after changing chunking or embedding settings.

## Local Development

Run the backend:

```sh
cd backend
pip install -r requirements.txt
$env:DATABASE_URL="postgresql://document_rag:document_rag@localhost:5432/document_rag"
$env:GEMINI_API_KEY="your-key"
uvicorn app.main:app --reload
```

Run the frontend:

```sh
cd frontend
npm install
npm run dev
```

The frontend calls `PUBLIC_API_BASE_URL`, defaulting to `http://localhost:8000`.

## Configurable RAG Knobs

The defaults in `.env.example` match the submitted behavior. Change these before upload if you want to compare retrieval behavior:

- `GEMINI_MODEL`
- `GEMINI_EMBEDDING_MODEL`, `GEMINI_EMBEDDING_DIMENSIONS`
- `DOCUMENT_EMBEDDING_TASK`, `QUERY_EMBEDDING_TASK`
- `CHUNK_TARGET_TOKENS`, `CHUNK_HARD_TOKEN_CAP`, `CHUNK_OVERLAP_TOKENS`
- `RETRIEVAL_RESULT_LIMIT`, `RETRIEVAL_CANDIDATE_MULTIPLIER`, `RETRIEVAL_MIN_CANDIDATES`, `RETRIEVAL_RRF_RANK_CONSTANT`

Current defaults:

```env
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
```

## What Is Implemented

### Tier 1 - Core

Implemented:

- PDF upload and text extraction.
- Page, block, paragraph, chunk, and citation metadata persistence.
- User question + retrieved document context sent to Gemini.
- Answers displayed with source references.
- Source references include document name, page range, passage excerpt, and citation rationale.
- Clear errors for empty uploads, missing documents, missing config, no indexed text, and invalid Gemini citations.

The app does not send the entire document to the LLM. Even for Tier 1 behavior, it stores and retrieves source chunks so answers stay grounded in selected passages.

### Tier 2 - Retrieval Quality

Implemented:

- Paragraph-aware chunking strategy instead of whole-document prompting.
- Hybrid retrieval:
  - Postgres full-text search for exact terms, names, acronyms, and page-local wording.
  - pgvector semantic search for meaning-based matches.
  - Reciprocal Rank Fusion to merge lexical and vector result lists.
- Gemini embeddings at ingestion with `gemini-embedding-001`.
- Query embedding at question time.
- Simple conversation history persisted in Postgres.
- Follow-up support by embedding recent chat context while keeping lexical retrieval focused on the current question.
- No random fallback citations; invalid or missing model citations return explicit errors.

### Tier 3 - Stretch

Implemented:

- Multiple document upload.
- Multiple selected documents per question.
- Hybrid retrieval filtered to the selected document IDs.
- Document deletion from the UI.
- Source excerpts that preserve document name and page range.

Not implemented yet:

- Clickable citation highlight overlay in the original PDF viewer.
- Full PDF.js source viewer.

## Extended Plan

These are the next steps from `PLAN.md`, left out of the current implementation to keep the submission focused:

- Add a PDF.js source viewer so each citation can open the exact PDF page.
- Draw citation highlight rectangles from stored block bounding boxes.
- Support multi-page citation highlights with one rectangle set per page.
- Improve parsing for tables, lists, headers, footers, and scanned PDFs.
- Add OCR for image-only PDFs.
- Add a background ingestion worker if parsing/embedding larger PDFs should not run inside the request path.
- Expand ingestion status beyond `parsing`, `ready`, and `failed` into finer-grained states such as `uploaded`, `extracting`, `chunking`, `embedding`, and `indexed`.
- Evaluate production managed services where appropriate:
  - Google Document AI Layout Parser for stronger layout extraction.
  - Vertex AI RAG Engine for managed retrieval infrastructure.
  - Vertex AI Search or Vertex AI Ranking API for production-grade search/reranking.

## Notes

- The current app is desktop-focused.
- Text-based PDFs work best.
- Existing uploads should be re-uploaded after changing chunking or embedding settings.
- `task/`, `.env`, and local agent instruction files are intentionally ignored by git.
