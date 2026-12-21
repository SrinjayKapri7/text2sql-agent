"""Runs before every test file: tests never send traces to Langfuse."""
import os

os.environ["TRACING_ENABLED"] = "false"
