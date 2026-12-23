#!/bin/sh
# Writes a throwaway .env for CI: random passwords, no real secrets, Langfuse off.
# The real OpenAI key is NOT written here: only the steps that need it get it (GitHub secret).
set -eu
[ ! -e .env ] || { echo ".env already exists, not touching it"; exit 1; }
pw() { python3 -c "import secrets; print(secrets.token_hex(24))"; }
REDIS_PW=$(pw)
cat > .env <<EOF
POSTGRES_HOST=localhost
POSTGRES_PORT=5433
POSTGRES_DB=shop
POSTGRES_ADMIN_USER=shop_admin
POSTGRES_ADMIN_PASSWORD=$(pw)
POSTGRES_READONLY_USER=agent_ro
POSTGRES_READONLY_PASSWORD=$(pw)
POSTGRES_AUDIT_USER=audit_writer
POSTGRES_AUDIT_PASSWORD=$(pw)
POSTGRES_AUTH_USER=auth_writer
POSTGRES_AUTH_PASSWORD=$(pw)
REDIS_PASSWORD=$REDIS_PW
REDIS_PORT=6379
REDIS_URL=redis://:$REDIS_PW@localhost:6379/0
API_KEYS=$(pw):admin_all
AUTH_JWT_SECRET=$(pw)
ADMIN_EMAILS=admin@example.com
OPENAI_API_KEY=not-set-in-ci-env-file
OPENAI_MODEL=gpt-6-luna:none
OPENAI_MODEL_HARD=gpt-6-luna:medium
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
EOF
echo ".env for CI written"
