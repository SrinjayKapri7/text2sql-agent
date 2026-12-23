"""Hand-written, vetted descriptions of the analytics views.
Never generated from data (data could contain injected instructions).
column = "" means the description is about the whole table."""

DOCS: list[tuple[str, str, str]] = [
    # ---------- customers ----------
    ("customers", "", "Customers. One row per customer_id (one per order). Join to orders on customer_id. Location is city/state in Brazil."),
    ("customers", "customer_id", "Customer key for ONE order. Join orders.customer_id."),
    ("customers", "customer_unique_id", "Real unique person. Use this to count unique customers or repeat buyers."),
    ("customers", "customer_zip_code_prefix", "First 5 digits of customer zip code."),
    ("customers", "customer_city", "Customer city name, lowercase, e.g. sao paulo, rio de janeiro."),
    ("customers", "customer_state", "Customer state, 2-letter Brazilian code, e.g. SP, RJ, MG."),

    # ---------- orders ----------
    ("orders", "", "Orders. One row per order. Central table: links customers (customer_id) to items, payments and reviews (order_id). Dates 2016-2018."),
    ("orders", "order_id", "Order key. Join order_items, order_payments, order_reviews on order_id."),
    ("orders", "customer_id", "Join customers.customer_id."),
    ("orders", "order_status", "Order status: delivered, shipped, canceled, unavailable, invoiced, processing, created, approved."),
    ("orders", "order_purchase_timestamp", "When the customer placed the order. Use for order date, month, year trends."),
    ("orders", "order_approved_at", "When the payment was approved."),
    ("orders", "order_delivered_carrier_date", "When the order was handed to the shipping carrier."),
    ("orders", "order_delivered_customer_date", "When the customer received the order. Delivery time = this minus order_purchase_timestamp."),
    ("orders", "order_estimated_delivery_date", "Promised delivery date. Late delivery = delivered_customer_date > this."),

    # ---------- order_items ----------
    ("order_items", "", "Items inside orders. One row per item. Use for revenue, sales per product, category or seller. Join orders (order_id), products (product_id), sellers (seller_id)."),
    ("order_items", "order_id", "Join orders.order_id."),
    ("order_items", "order_item_id", "Item number inside the order: 1, 2, 3..."),
    ("order_items", "product_id", "Join products.product_id."),
    ("order_items", "seller_id", "Join sellers.seller_id."),
    ("order_items", "shipping_limit_date", "Deadline for the seller to hand the item to the carrier."),
    ("order_items", "price", "Item price in BRL (Brazilian real). Revenue = SUM(price)."),
    ("order_items", "freight_value", "Shipping cost of the item in BRL."),

    # ---------- order_payments ----------
    ("order_payments", "", "Payments for orders. An order can have several payment rows. Join orders on order_id."),
    ("order_payments", "order_id", "Join orders.order_id."),
    ("order_payments", "payment_type", "Payment method: credit_card, boleto, voucher, debit_card, not_defined."),
    ("order_payments", "payment_value", "Amount paid in BRL. Total paid per order = SUM(payment_value)."),

    # ---------- order_reviews ----------
    ("order_reviews", "", "Customer reviews of orders. Join orders on order_id. Use for satisfaction / rating questions."),
    ("order_reviews", "review_id", "Review key (not unique)."),
    ("order_reviews", "order_id", "Join orders.order_id."),
    ("order_reviews", "review_score", "Rating from 1 (worst) to 5 (best). Average rating = AVG(review_score)."),
    ("order_reviews", "review_creation_date", "When the review survey was sent to the customer."),
    ("order_reviews", "review_answer_timestamp", "When the customer answered the review."),

    # ---------- products ----------
    ("products", "", "Products. One row per product. No product names or prices here (price is in order_items). Join order_items on product_id."),
    ("products", "product_id", "Product key. Join order_items.product_id."),
    ("products", "product_category_name", "Category name in Portuguese. NULL = the product has no category. To show or group categories, use product_category_name_english."),
    ("products", "product_category_name_english", "Category name in English, e.g. health_beauty, bed_bath_table. Use to show, group or filter categories. Also NULL when a category exists but has no English translation, so never use it to find products without a category."),
    ("products", "product_name_length", "Number of characters in the product name."),
    ("products", "product_description_length", "Number of characters in the product description."),
    ("products", "product_photos_qty", "Number of product photos."),
    ("products", "product_weight_g", "Product weight in grams."),
    ("products", "product_length_cm", "Product length in cm."),
    ("products", "product_height_cm", "Product height in cm."),
    ("products", "product_width_cm", "Product width in cm."),

    # ---------- sellers ----------
    ("sellers", "", "Sellers (shops) on the marketplace. Join order_items on seller_id."),
    ("sellers", "seller_id", "Seller key. Join order_items.seller_id."),
    ("sellers", "seller_zip_code_prefix", "First 5 digits of seller zip code."),
    ("sellers", "seller_city", "Seller city name, lowercase."),
    ("sellers", "seller_state", "Seller state, 2-letter Brazilian code, e.g. SP, RJ."),
]