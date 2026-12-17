-- Allow status 'redacted' (output guardrail changed the result). Run as admin.
\set ON_ERROR_STOP on
ALTER TABLE audit.query_log DROP CONSTRAINT IF EXISTS query_log_status_check;
ALTER TABLE audit.query_log ADD CONSTRAINT query_log_status_check
    CHECK (status IN ('ok', 'error', 'blocked', 'redacted'));