from app.graph.schema import allowed_tables, get_schema_text


def test_schema_lists_views():
    assert {"orders", "customers", "products"} <= allowed_tables()


def test_schema_text_has_columns():
    text = get_schema_text()
    assert "orders(" in text and "order_id" in text


def test_sensitive_columns_not_in_schema():
    text = get_schema_text()
    for col in ("customer_email", "customer_phone", "review_comment_message"):
        assert col not in text