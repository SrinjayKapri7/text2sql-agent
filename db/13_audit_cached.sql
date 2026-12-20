-- Allow status 'cached' (answer served from the semantic cache, no SQL executed). Run as admin.
\set ON_ERROR_STOP on
ALTER TABLE audit.query_log DROP CONSTRAINT IF EXISTS query_log_status_check;
ALTER TABLE audit.query_log ADD CONSTRAINT query_log_status_check
    CHECK (status IN ('ok', 'error', 'blocked', 'redacted', 'off_topic', 'cached'));
