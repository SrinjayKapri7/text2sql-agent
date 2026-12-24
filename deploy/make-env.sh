#!/bin/bash
# Once, on the server: writes .env with NEW random passwords. Nothing is copied from your PC's .env.
# Usage: bash deploy/make-env.sh 13-234-10-20.sslip.io you@gmail.com
set -euo pipefail
cd "$(dirname "$0")/.."
host=${1:?usage: make-env.sh <host> <admin email>}
email=${2:?usage: make-env.sh <host> <admin email>}
[ ! -e .env ] || { echo ".env already exists, not touching it"; exit 1; }

pw() { openssl rand -hex 24; }
ask() { local v; read -rsp "$1 (paste, nothing is shown): " v; echo >&2; printf '%s' "${v//[$'\r\n\t ']/}"; }

openai=$(ask "OpenAI key for the live app")
[[ $openai == sk-* ]] || { echo "That is not an OpenAI key (sk-...)"; exit 1; }
lf_public=$(ask "Langfuse public key")
lf_secret=$(ask "Langfuse secret key")
read -rp "Langfuse URL [https://cloud.langfuse.com]: " lf_url

redis=$(pw)
umask 077                        # only this user can read the file
cat > .env <<EOF
COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml
SITE_HOST=$host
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
REDIS_PASSWORD=$redis
REDIS_PORT=6379
REDIS_URL=redis://:$redis@localhost:6379/0
API_KEYS=$(pw):admin_all
AUTH_JWT_SECRET=$(pw)
ADMIN_EMAILS=$email
OPENAI_API_KEY=$openai
OPENAI_MODEL=gpt-6-luna:none
OPENAI_MODEL_HARD=gpt-6-luna:medium
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
LANGFUSE_PUBLIC_KEY=$lf_public
LANGFUSE_SECRET_KEY=$lf_secret
LANGFUSE_BASE_URL=${lf_url:-https://cloud.langfuse.com}
LANGFUSE_ENVIRONMENT=production
PROMPT_LABEL=production
EOF
echo ".env written"
