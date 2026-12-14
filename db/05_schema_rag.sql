CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS rag;

CREATE TABLE IF NOT EXISTS rag.schema_docs (
    id          serial PRIMARY KEY,
    table_name  text NOT NULL,
    column_name text NOT NULL DEFAULT '',
    content     text NOT NULL,
    embedding   vector(1536) NOT NULL,
    UNIQUE (table_name, column_name)
);

GRANT USAGE ON SCHEMA rag TO :"ro_user";
GRANT SELECT ON rag.schema_docs TO :"ro_user";