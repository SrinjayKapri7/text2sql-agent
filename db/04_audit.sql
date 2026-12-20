\set ON_ERROR_STOP on

CREATE SCHEMA IF NOT EXISTS audit;
REVOKE ALL ON SCHEMA audit FROM PUBLIC;

CREATE TABLE IF NOT EXISTS audit.query_log (
    id          bigserial PRIMARY KEY,
    ts          timestamptz NOT NULL DEFAULT now(),
    user_id     text,
    question    text,
    sql         text NOT NULL,
    status      text NOT NULL CHECK (status IN ('ok', 'error', 'blocked', 'redacted', 'off_topic', 'cached')),
    row_count   integer,
    duration_ms integer,
    error       text
);

-- create audit_writer if missing (psql vars don't work inside DO $$ blocks, so use \gexec)
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'audit_user', :'audit_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'audit_user') \gexec

ALTER ROLE :"audit_user" WITH LOGIN PASSWORD :'audit_password';
ALTER ROLE :"audit_user" SET statement_timeout = '2s';

GRANT CONNECT ON DATABASE :"db" TO :"audit_user";
GRANT USAGE ON SCHEMA audit TO :"audit_user";
GRANT INSERT ON audit.query_log TO :"audit_user";
GRANT USAGE ON SEQUENCE audit.query_log_id_seq TO :"audit_user";