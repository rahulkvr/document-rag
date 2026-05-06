# Document RAG

Desktop document Q&A app for the Pharos Labs take-home task.

## Stack

- SvelteKit frontend
- FastAPI backend
- PostgreSQL with pgvector
- Gemini via the Google GenAI Python SDK
- PyMuPDF/PyMuPDF4LLM PDF extraction

## Run with Docker Compose

1. Copy `.env.example` to `.env`.
2. Set `GEMINI_API_KEY`.
3. Optionally change `GEMINI_MODEL` or `GEMINI_EMBEDDING_DIMENSIONS`.
4. Start the stack:

```sh
docker compose up --build
```

Frontend: `http://localhost:5173`

Backend docs: `http://localhost:8000/docs`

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

## Tier 1 Behavior

- Upload one or more text-based PDFs.
- Extract page/block text and bounding boxes.
- Build paragraph-aware chunks during ingestion.
- Store documents, pages, blocks, paragraphs, chunks, messages, and citations in Postgres.
- Retrieve top chunks with Postgres full-text search.
- Ask Gemini to answer using only retrieved chunks.
- Validate citation chunk IDs before displaying source excerpts.

## Tier 2 Retrieval Quality

- Embed chunks during upload with `gemini-embedding-001`.
- Store embeddings in pgvector.
- Embed the user question at query time.
- Retrieve with both Postgres full-text search and pgvector semantic search.
- Merge lexical and vector candidates with Reciprocal Rank Fusion.
- Include recent conversation messages as lightweight follow-up context.
- Return clear errors if selected documents lack embeddings or Gemini returns invalid citations.
