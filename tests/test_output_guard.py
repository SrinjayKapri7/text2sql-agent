import os
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from app.graph.nodes import output_guard
from app.graph.output_guard import MAX_ROWS, redact, scan_output


def test_guardrails_ai_redacts_email_and_card():
    out, n = redact("contact ana.silva@example.com, card 4111 1111 1111 1111")
    assert n >= 1
    assert "ana.silva@example.com" not in out
    assert "4111 1111 1111 1111" not in out


def test_regex_redacts_brazilian_cpf_and_phone():
    out, n = redact("cpf 123.456.789-09 tel (11) 91234-5678")
    assert n >= 2
    assert "123.456.789-09" not in out
    assert "91234-5678" not in out


def test_normal_values_untouched():
    for v in ["sao paulo", "SP", "credit_card", "4244733e06e7ecb4970a6e2683c13e61", "01310", 123.45, 99441]:
        assert redact(v) == (v, 0)


def test_sensitive_columns_dropped():
    cols, rows, report = scan_output(
        ["customer_state", "customer_email", "n"],
        [("SP", "x@y.com", 10)],
    )
    assert cols == ["customer_state", "n"]
    assert rows == [("SP", 10)]
    assert report["dropped_columns"] == ["customer_email"]


def test_rows_are_capped():
    _, rows, report = scan_output(["n"], [(i,) for i in range(MAX_ROWS + 50)])
    assert len(rows) == MAX_ROWS
    assert report["truncated"] is True


def test_clean_result_passes_unchanged():
    cols, rows, report = scan_output(["state", "n"], [("SP", 41746), ("RJ", 12852)])
    assert rows == [("SP", 41746), ("RJ", 12852)]
    assert report == {"dropped_columns": [], "redactions": 0, "truncated": False}


def test_redaction_is_audited():
    out = output_guard({
        "question": "test", "user_id": "e2e-redact", "sql": "SELECT 1",
        "columns": ["note"], "rows": [("mail me at ana@example.com",)],
    })
    assert "ana@example.com" not in out["rows"][0][0]

    with psycopg.connect(host="127.0.0.1", port=5433, dbname=os.environ["POSTGRES_DB"],
                         user=os.environ["POSTGRES_ADMIN_USER"],
                         password=os.environ["POSTGRES_ADMIN_PASSWORD"]) as conn:
        status = conn.execute(
            "SELECT status FROM audit.query_log WHERE user_id = 'e2e-redact' ORDER BY id DESC LIMIT 1"
        ).fetchone()[0]
    assert status == "redacted"


@pytest.mark.skipif(not os.path.isdir("/proc/self/fd"), reason="counts open files the Linux way")
def test_pii_check_does_not_leak_open_files():
    """Found by the load test: every check left 5 files open, until the API could open no more."""
    redact("warm up 1234567890")
    before = len(os.listdir("/proc/self/fd"))
    with ThreadPoolExecutor(4) as pool:           # the API answers in several threads
        list(pool.map(lambda i: redact(f"id {i} 1234567890"), range(40)))
    assert len(os.listdir("/proc/self/fd")) - before < 10


def test_pii_model_is_loaded_before_the_first_visitor(monkeypatch):
    """Found by the load test: 10 first visitors at once loaded 10 copies of the model."""
    import asyncio

    from app import main
    from app.graph import output_guard as guard, schema

    monkeypatch.setattr(schema, "allowed_tables", lambda: set())       # no database needed here
    guard._pii_guard.cache_clear()

    async def start_the_app() -> int:
        async with main.lifespan(main.app):
            return guard._pii_guard.cache_info().currsize
    assert asyncio.run(start_the_app()) == 1
