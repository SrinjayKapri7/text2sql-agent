"""Vetted question → SQL examples. Hand-checked only, never generated from user input
(poisoning guard). Re-run scripts.build_schema_index after editing."""

EXAMPLES: list[tuple[str, str]] = [
    ("How many orders are there?",
     "SELECT COUNT(*) AS total_orders FROM orders"),

    ("How many unique customers do we have?",
     "SELECT COUNT(DISTINCT customer_unique_id) AS unique_customers FROM customers"),

    ("Number of orders per order status",
     "SELECT order_status, COUNT(*) AS n FROM orders GROUP BY order_status ORDER BY n DESC"),

    ("Top 5 product categories by total revenue",
     "SELECT p.product_category_name_english AS category, SUM(oi.price) AS revenue "
     "FROM order_items oi JOIN products p ON p.product_id = oi.product_id "
     "GROUP BY category ORDER BY revenue DESC LIMIT 5"),

    ("Monthly number of orders in 2017",
     "SELECT date_trunc('month', order_purchase_timestamp) AS month, COUNT(*) AS orders "
     "FROM orders WHERE order_purchase_timestamp >= '2017-01-01' "
     "AND order_purchase_timestamp < '2018-01-01' GROUP BY month ORDER BY month"),

    ("Average review score per month",
     "SELECT date_trunc('month', o.order_purchase_timestamp) AS month, "
     "ROUND(AVG(r.review_score), 2) AS avg_score "
     "FROM order_reviews r JOIN orders o ON o.order_id = r.order_id "
     "GROUP BY month ORDER BY month"),

    ("Which payment method is used most by customers in SP?",
     "SELECT p.payment_type, COUNT(*) AS n FROM customers c "
     "JOIN orders o ON o.customer_id = c.customer_id "
     "JOIN order_payments p ON p.order_id = o.order_id "
     "WHERE c.customer_state = 'SP' GROUP BY p.payment_type ORDER BY n DESC"),

    ("Average delivery time in days per customer state",
     "SELECT c.customer_state, "
     "ROUND(AVG(EXTRACT(EPOCH FROM (o.order_delivered_customer_date - o.order_purchase_timestamp)) / 86400)::numeric, 2) AS avg_days "
     "FROM orders o JOIN customers c ON c.customer_id = o.customer_id "
     "WHERE o.order_delivered_customer_date IS NOT NULL "
     "GROUP BY c.customer_state ORDER BY avg_days DESC"),

    ("What percentage of delivered orders arrived late?",
     "SELECT ROUND(100.0 * AVG(CASE WHEN order_delivered_customer_date > order_estimated_delivery_date "
     "THEN 1 ELSE 0 END), 2) AS late_pct FROM orders "
     "WHERE order_delivered_customer_date IS NOT NULL"),

    ("Top 10 sellers by revenue",
     "SELECT oi.seller_id, s.seller_state, SUM(oi.price) AS revenue "
     "FROM order_items oi JOIN sellers s ON s.seller_id = oi.seller_id "
     "GROUP BY oi.seller_id, s.seller_state ORDER BY revenue DESC LIMIT 10"),

    ("What is the average order value?",
     "SELECT ROUND(AVG(order_total), 2) AS avg_order_value FROM "
     "(SELECT order_id, SUM(payment_value) AS order_total FROM order_payments GROUP BY order_id) t"),

    ("How many customers ordered more than once?",
     "SELECT COUNT(*) AS repeat_customers FROM "
     "(SELECT c.customer_unique_id FROM customers c JOIN orders o ON o.customer_id = c.customer_id "
     "GROUP BY c.customer_unique_id HAVING COUNT(*) > 1) t"),
]