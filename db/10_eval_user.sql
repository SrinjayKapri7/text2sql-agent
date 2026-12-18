-- App user 'eval' for the eval script: sees all states, own rows in the audit log. Run as admin.
\set ON_ERROR_STOP on
INSERT INTO auth.user_regions VALUES ('eval', '*') ON CONFLICT DO NOTHING;