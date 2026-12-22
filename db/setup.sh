#!/bin/sh
# Views, roles, audit log, RLS... in the right order. Safe to run again. Used by `docker compose run --rm setup`.
# 01 + 02 are run by scripts/load_data.py. 08 + 09 are skipped: 04 and 13 already contain them.
set -eu
for f in 03_readonly_and_views 04_audit 05_schema_rag 06_rls 07_fewshot \
         10_eval_user 11_rls_fast_path 12_app_users 13_audit_cached; do
  echo "== $f"
  tr -d '\r' < "/db/$f.sql" | psql -q -X -v ON_ERROR_STOP=1 \
    -v db="$PGDATABASE" \
    -v ro_user="$RO_USER" -v ro_password="$RO_PASSWORD" \
    -v audit_user="$AUDIT_USER" -v audit_password="$AUDIT_PASSWORD" \
    -v auth_user="$AUTH_USER" -v auth_password="$AUTH_PASSWORD" \
    -f -
done
echo "database is ready"
