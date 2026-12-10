ALTER TABLE raw.orders
    ADD FOREIGN KEY (customer_id) REFERENCES raw.customers;
ALTER TABLE raw.order_items
    ADD FOREIGN KEY (order_id)   REFERENCES raw.orders,
    ADD FOREIGN KEY (product_id) REFERENCES raw.products,
    ADD FOREIGN KEY (seller_id)  REFERENCES raw.sellers;
ALTER TABLE raw.order_payments
    ADD FOREIGN KEY (order_id) REFERENCES raw.orders;
ALTER TABLE raw.order_reviews
    ADD FOREIGN KEY (order_id) REFERENCES raw.orders;

CREATE INDEX ON raw.orders (customer_id);
CREATE INDEX ON raw.orders (order_purchase_timestamp);
CREATE INDEX ON raw.order_items (product_id);
CREATE INDEX ON raw.order_items (seller_id);
CREATE INDEX ON raw.order_reviews (order_id);
CREATE INDEX ON raw.geolocation (geolocation_zip_code_prefix);