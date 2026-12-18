-- Speed-up for RLS (eval q26 hit the 5 s timeout). Run as admin AFTER 06. Security is unchanged.
-- 1. JIT off for agent_ro: RLS makes the planner over-estimate cost → JIT compiles every
--    bigger query, which took ~half the time. Our queries are short; JIT only adds delay.
-- 2. Fast path in the child-table policies: a '*' user skips the EXISTS join chain.
--    Everyone else still goes through EXISTS → customers policy (same rule as before).
\set ON_ERROR_STOP on
ALTER ROLE :"ro_user" SET jit = off;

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