-- Google-login users of the web UI. Run as admin AFTER 06.
-- Uses psql variables: auth_user, auth_password, db
-- Email (verified by Google) → app user_id (the RLS identity). No passwords are stored.
\set ON_ERROR_STOP on

CREATE TABLE IF NOT EXISTS auth.app_users (
    email       text PRIMARY KEY CHECK (email = lower(email)),
    user_id     text NOT NULL,                    -- e.g. 'admin_all' or 'demo'
    first_login timestamptz NOT NULL DEFAULT now(),
    last_login  timestamptz NOT NULL DEFAULT now()
);
REVOKE ALL ON auth.app_users FROM PUBLIC;         -- agent_ro gets nothing on this table

-- Demo user for everyone who is not an admin: 3 biggest states only
INSERT INTO auth.user_regions VALUES ('demo', 'SP'), ('demo', 'RJ'), ('demo', 'MG')
ON CONFLICT DO NOTHING;

-- auth_writer: the API uses it ONLY to look up / add rows in auth.app_users
SELECT format('CREATE ROLE %I LOGIN', :'auth_user')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'auth_user') \gexec
ALTER ROLE :"auth_user" WITH LOGIN PASSWORD :'auth_password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
ALTER ROLE :"auth_user" SET statement_timeout = '2s';

GRANT CONNECT ON DATABASE :"db" TO :"auth_user";
GRANT USAGE ON SCHEMA auth TO :"auth_user";
GRANT SELECT, INSERT, UPDATE (last_login) ON auth.app_users TO :"auth_user";