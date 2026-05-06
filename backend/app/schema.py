def build_schema_sql(embedding_dimensions: int) -> str:
    """Build schema SQL with a pgvector column matching the configured embedding size."""

    return f"""
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
  id uuid PRIMARY KEY,
  filename text NOT NULL,
  mime_type text NOT NULL,
  size_bytes bigint NOT NULL,
  content_hash text NOT NULL,
  page_count integer NOT NULL DEFAULT 0,
  status text NOT NULL CHECK (status IN ('parsing', 'ready', 'failed')),
  error text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS pages (
  id uuid PRIMARY KEY,
  document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  page_number integer NOT NULL,
  width double precision NOT NULL,
  height double precision NOT NULL,
  text text NOT NULL,
  UNIQUE (document_id, page_number)
);

CREATE TABLE IF NOT EXISTS blocks (
  id uuid PRIMARY KEY,
  document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  page_number integer NOT NULL,
  block_index integer NOT NULL,
  block_type text NOT NULL,
  text text NOT NULL,
  bbox jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS paragraphs (
  id uuid PRIMARY KEY,
  document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  page_start integer NOT NULL,
  page_end integer NOT NULL,
  text text NOT NULL,
  block_ids uuid[] NOT NULL,
  bbox_rects jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS chunks (
  id uuid PRIMARY KEY,
  document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  page_start integer NOT NULL,
  page_end integer NOT NULL,
  paragraph_ids uuid[] NOT NULL,
  block_ids uuid[] NOT NULL,
  chunk_text text NOT NULL,
  embedding_text text NOT NULL,
  embedding vector({embedding_dimensions}),
  section_path text NOT NULL DEFAULT '',
  token_count integer NOT NULL,
  bbox_rects jsonb NOT NULL,
  search_vector tsvector GENERATED ALWAYS AS (
    to_tsvector('english', section_path || ' ' || chunk_text)
  ) STORED
);

CREATE TABLE IF NOT EXISTS messages (
  id uuid PRIMARY KEY,
  role text NOT NULL CHECK (role IN ('user', 'assistant')),
  content text NOT NULL,
  document_ids uuid[] NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS citations (
  id uuid PRIMARY KEY,
  message_id uuid NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
  chunk_id uuid NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
  document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  page_start integer NOT NULL,
  page_end integer NOT NULL,
  excerpt text NOT NULL,
  rationale text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS documents_status_idx ON documents(status);
CREATE INDEX IF NOT EXISTS chunks_document_id_idx ON chunks(document_id);
CREATE INDEX IF NOT EXISTS chunks_search_vector_idx ON chunks USING gin(search_vector);

ALTER TABLE chunks
ADD COLUMN IF NOT EXISTS embedding vector({embedding_dimensions});

CREATE INDEX IF NOT EXISTS chunks_embedding_idx
ON chunks USING hnsw (embedding vector_cosine_ops)
WHERE embedding IS NOT NULL;
"""
