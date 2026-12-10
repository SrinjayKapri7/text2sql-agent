-- Run as admin through psql. Uses psql variables: ro_user, ro_password, db
\set ON_ERROR_STOP on

-- 1. Read-only login role (create once; password reset on every run)
SELECT format('CREATE ROLE %I LOGIN', :'ro_user')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'ro_user') \gexec
ALTER ROLE :"ro_user" WITH LOGIN PASSWORD :'ro_password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
ALTER ROLE :"ro_user" SET default_transaction_read_only = on;  -- every transaction is read-only
ALTER ROLE :"ro_user" SET statement_timeout = '5s';            -- kills slow or heavy queries
ALTER ROLE :"ro_user" SET search_path = analytics;             -- unqualified names = views

-- 2. Nobody gets access by default
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO :"ro_user";
REVOKE ALL ON SCHEMA raw FROM PUBLIC;

-- 3. Safe views (rebuilt on every run)
DROP SCHEMA IF EXISTS analytics CASCADE;
CREATE SCHEMA analytics;

CREATE VIEW analytics.customers AS          -- email + phone left out
SELECT customer_id, customer_unique_id, customer_zip_code_prefix, customer_city, customer_state
FROM raw.customers;

CREATE VIEW analytics.order_payments AS     -- installments + sequence left out
SELECT order_id, payment_type, payment_value
FROM raw.order_payments;

CREATE VIEW analytics.order_reviews AS      -- free-text title/message left out
SELECT review_id, order_id, review_score, review_creation_date, review_answer_timestamp
FROM raw.order_reviews;

CREATE VIEW analytics.orders      AS SELECT * FROM raw.orders;
CREATE VIEW analytics.order_items AS SELECT * FROM raw.order_items;
CREATE VIEW analytics.sellers     AS SELECT * FROM raw.sellers;

CREATE VIEW analytics.products AS           -- English category name joined in
SELECT p.*, t.product_category_name_english
FROM raw.products p
LEFT JOIN raw.product_category_translation t USING (product_category_name);

-- 4. agent_ro may only SELECT from the views
GRANT USAGE ON SCHEMA analytics TO :"ro_user";
GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO :"ro_user";