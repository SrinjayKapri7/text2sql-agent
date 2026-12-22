"""Shared by the tracing tests: spans go to memory instead of Langfuse Cloud (no network)."""
import pytest
from langfuse import Langfuse
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.core import tracing

EXPORTER = InMemorySpanExporter()
LF = Langfuse(public_key="pk-lf-test", secret_key="sk-lf-test", base_url="http://127.0.0.1:9",
              span_exporter=EXPORTER, mask=tracing.mask_pii)


@pytest.fixture
def traced(monkeypatch):
    """Tracing ON, but into memory."""
    LF.flush()
    EXPORTER.clear()
    monkeypatch.setattr(tracing, "get_langfuse", lambda: LF)
    yield EXPORTER


def spans():
    LF.flush()
    return EXPORTER.get_finished_spans()
