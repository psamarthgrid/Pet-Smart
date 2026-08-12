-- pgvector for semantic/embedding search (stands in for Vertex AI Vector Search).
CREATE EXTENSION IF NOT EXISTS vector;

-- gen_random_uuid() for primary keys.
CREATE EXTENSION IF NOT EXISTS pgcrypto;
