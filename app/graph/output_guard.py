"""Output guardrail: last check before results reach the user.
Guardrails AI DetectPII (Presidio, runs locally) + regex for Brazilian formats,
sensitive-column drop, row cap."""
import os
import re
from functools import lru_cache
from typing import Any

from guardrails import Guard
from guardrails_ai.detect_pii import DetectPII

# Guardrails' default (async) mode opens a new event loop for every check on Linux and never closes it:
# 5 open files each, so the API ran out of files after ~200 checks. We have one validator, so running
# it directly gives the same result. Set in code, so no server can forget it.
os.environ["GUARDRAILS_RUN_SYNC"] = "true"

MAX_ROWS = 100
PII_ENTITIES = ["EMAIL_ADDRESS", "PHONE_NUMBER", "CREDIT_CARD"]

# column names that must never be shown, whatever the SQL did
SENSITIVE_COLUMN_WORDS = ("email", "phone", "password", "cpf", "card", "comment", "message")

# Brazilian formats Presidio may miss (run AFTER Presidio)
BR_PATTERNS = {
    "CPF":      re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"),
    "BR_PHONE": re.compile(r"(?:\+?55[\s-]?)?\(?\d{2,3}\)?[\s-]\d{4,5}[\s-]\d{4}\b"),
}

# only cells that could hold PII go to Presidio (fast path for everything else)
SUSPICIOUS = re.compile(r"@|\d[\d\s().+-]{6,}\d")
PLACEHOLDER = re.compile(r"<[A-Z_]+>")       # e.g. <EMAIL_ADDRESS>, <CPF>


@lru_cache
def _pii_guard() -> Guard:
    return Guard().use(DetectPII(pii_entities=PII_ENTITIES, on_fail="fix", use_local=True))


def redact(value: Any) -> tuple[Any, int]:
    """Redact PII inside one cell. Returns (new value, number of redactions)."""
    if not isinstance(value, str) or not SUSPICIOUS.search(value):
        return value, 0                                   # numbers, dates, plain text: skip

    before = len(PLACEHOLDER.findall(value))
    # 1) Guardrails AI DetectPII. With on_fail="fix", validated_output is the anonymized text
    value = _pii_guard().validate(value).validated_output
    # 2) Brazilian formats Presidio didn't catch
    for name, pattern in BR_PATTERNS.items():
        value = pattern.sub(f"<{name}>", value)
    return value, len(PLACEHOLDER.findall(value)) - before


def scan_output(columns: list[str], rows: list[tuple]) -> tuple[list[str], list[tuple], dict]:
    """Returns (safe columns, safe rows, report)."""
    # 1. drop sensitive columns by name
    keep = [i for i, c in enumerate(columns)
            if not any(w in c.lower() for w in SENSITIVE_COLUMN_WORDS)]
    dropped = [c for i, c in enumerate(columns) if i not in keep]
    safe_cols = [columns[i] for i in keep]

    # 2. cap the number of rows
    truncated = len(rows) > MAX_ROWS
    rows = rows[:MAX_ROWS]

    # 3. redact PII in every remaining cell
    safe_rows, redactions = [], 0
    for row in rows:
        new_row = []
        for i in keep:
            v, n = redact(row[i])
            new_row.append(v)
            redactions += n
        safe_rows.append(tuple(new_row))

    report = {"dropped_columns": dropped, "redactions": redactions, "truncated": truncated}
    return safe_cols, safe_rows, report