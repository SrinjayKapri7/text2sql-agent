-- Vetted few-shot examples (question → SQL) for dynamic few-shot. Admin writes, agent_ro reads.
\set ON_ERROR_STOP on

CREATE TABLE IF NOT EXISTS rag.fewshot (
    id        serial PRIMARY KEY,
    question  text NOT NULL UNIQUE,
    sql       text NOT NULL,
    embedding public.vector(1536) NOT NULL
);

GRANT SELECT ON rag.fewshot TO :"ro_user";