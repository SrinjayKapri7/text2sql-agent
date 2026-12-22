# Backend API image. Two stages: the builder installs everything, the final image only gets the result.
FROM python:3.12-slim-trixie AS builder
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /srv

# exact versions from uv.lock, no dev tools. Code changes don't re-run this layer.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# PII models (spaCy en_core_web_lg + nltk data) go inside the image: nothing to download at start.
# The last command stops the build if a download failed (the installer only prints a warning).
RUN mkdir -p .venv/nltk_data \
    && NLTK_DATA=/srv/.venv/nltk_data .venv/bin/python -m guardrails_ai.detect_pii.post_install \
    && NLTK_DATA=/srv/.venv/nltk_data .venv/bin/python -c "import en_core_web_lg, nltk; \
nltk.data.find('tokenizers/punkt'); nltk.data.find('tokenizers/punkt_tab')"

# OpenAI tokenizer file for the embedding model (otherwise downloaded at every start)
RUN TIKTOKEN_CACHE_DIR=/srv/.venv/tiktoken .venv/bin/python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"


FROM python:3.12-slim-trixie
RUN useradd --create-home --uid 10001 app
WORKDIR /srv
ENV PATH=/srv/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    TIKTOKEN_CACHE_DIR=/srv/.venv/tiktoken TLDEXTRACT_CACHE=/tmp/tldextract

COPY --from=builder /srv/.venv ./.venv
# Guardrails AI: no telemetry, no remote inference
RUN printf 'enable_metrics=false\nuse_remote_inferencing=false\n' > /home/app/.guardrailsrc
COPY db ./db
COPY scripts ./scripts
COPY app ./app

USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=60s --retries=5 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
