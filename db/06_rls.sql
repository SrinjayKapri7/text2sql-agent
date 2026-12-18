-- Row-level security. Run as admin AFTER 03 (03 rebuilds the views).
-- Re-run after: load_data.py, 03_readonly_and_views.sql
\set ON_ERROR_STOP on

-- 1. Who may see which states ('*' = all). Admin manages this table.
CREATE SCHEMA IF NOT EXISTS auth;
CREATE TABLE IF NOT EXISTS auth.user_regions (
    user_id text NOT NULL,
    state   text NOT NULL,          -- 'SP', 'RJ', ... or '*'
    PRIMARY KEY (user_id, state)
);
INSERT INTO auth.user_regions VALUES
    ('admin_all', '*'), ('sp_manager', 'SP'), ('rj_manager', 'RJ'), ('e2e', '*'), ('eval', '*')
ON CONFLICT DO NOTHING;

-- 2. Non-superuser owner for the views, so RLS applies to them
SELECT 'CREATE ROLE analytics_owner NOLOGIN'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'analytics_owner') \gexec
GRANT USAGE ON SCHEMA raw, auth TO analytics_owner;
GRANT SELECT ON ALL TABLES IN SCHEMA raw TO analytics_owner;
GRANT SELECT ON auth.user_regions TO analytics_owner;

ALTER VIEW analytics.customers      OWNER TO analytics_owner;
ALTER VIEW analytics.orders         OWNER TO analytics_owner;
ALTER VIEW analytics.order_items    OWNER TO analytics_owner;
ALTER VIEW analytics.order_payments OWNER TO analytics_owner;
ALTER VIEW analytics.order_reviews  OWNER TO analytics_owner;
ALTER VIEW analytics.products       OWNER TO analytics_owner;
ALTER VIEW analytics.sellers        OWNER TO analytics_owner;

-- 3. The current user's allowed states, as an array: {SP} or {*}
--    SECURITY DEFINER: runs as admin, so callers don't need access to auth.user_regions
CREATE OR REPLACE FUNCTION auth.my_states() RETURNS text[]
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog
AS $$
    SELECT coalesce(array_agg(r.state), '{}')
    FROM auth.user_regions r
    WHERE r.user_id = current_setting('app.user_id', true)
$$;
REVOKE ALL ON FUNCTION auth.my_states() FROM PUBLIC;
GRANT USAGE ON SCHEMA auth TO :"ro_user";
GRANT EXECUTE ON FUNCTION auth.my_states() TO analytics_owner, :"ro_user";

-- 4. Policies. (SELECT auth.my_states()) runs ONCE per query, not once per row → fast.
ALTER TABLE raw.customers      ENABLE ROW LEVEL SECURITY;
ALTER TABLE raw.orders         ENABLE ROW LEVEL SECURITY;
ALTER TABLE raw.order_items    ENABLE ROW LEVEL SECURITY;
ALTER TABLE raw.order_payments ENABLE ROW LEVEL SECURITY;
ALTER TABLE raw.order_reviews  ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS by_region ON raw.customers;
CREATE POLICY by_region ON raw.customers FOR SELECT TO analytics_owner
    USING (
        '*' = ANY ((SELECT auth.my_states())::text[])
        OR customer_state::text = ANY ((SELECT auth.my_states())::text[])
    );

-- Child tables: '*' users skip the EXISTS chain (fast path, see 11); others follow customers.
DROP POLICY IF EXISTS by_region ON raw.orders;
CREATE POLICY by_region ON raw.orders FOR SELECT TO analytics_owner
    USING (
        '*' = ANY ((SELECT auth.my_states())::text[])
        OR EXISTS (SELECT 1 FROM raw.customers c WHERE c.customer_id = orders.customer_id)
    );

DROP POLICY IF EXISTS by_region ON raw.order_items;
CREATE POLICY by_region ON raw.order_items FOR SELECT TO analytics_owner
    USING (
        '*' = ANY ((SELECT auth.my_states())::text[])
        OR EXISTS (SELECT 1 FROM raw.orders o WHERE o.order_id = order_items.order_id)
    );

DROP POLICY IF EXISTS by_region ON raw.order_payments;
CREATE POLICY by_region ON raw.order_payments FOR SELECT TO analytics_owner
    USING (
        '*' = ANY ((SELECT auth.my_states())::text[])
        OR EXISTS (SELECT 1 FROM raw.orders o WHERE o.order_id = order_payments.order_id)
    );

DROP POLICY IF EXISTS by_region ON raw.order_reviews;
CREATE POLICY by_region ON raw.order_reviews FOR SELECT TO analytics_owner
    USING (
        '*' = ANY ((SELECT auth.my_states())::text[])
        OR EXISTS (SELECT 1 FROM raw.orders o WHERE o.order_id = order_reviews.order_id)
    );

-- 5. The old per-row function is no longer used
DROP FUNCTION IF EXISTS auth.can_see_state(text);