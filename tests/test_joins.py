from app.graph.joins import connect_tables


def test_customers_and_payments_need_orders():
    assert set(connect_tables(["customers", "order_payments"])) == {"customers", "order_payments", "orders"}


def test_products_and_sellers_need_order_items():
    assert set(connect_tables(["products", "sellers"])) == {"products", "sellers", "order_items"}


def test_customers_and_products_need_two_bridges():
    assert set(connect_tables(["customers", "products"])) == {"customers", "products", "orders", "order_items"}


def test_single_table_unchanged():
    assert connect_tables(["orders"]) == ["orders"]