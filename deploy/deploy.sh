#!/bin/bash
# Put the newest GREEN commit live:   bash deploy/deploy.sh
# Go back to an older one:            bash deploy/deploy.sh <full commit id>
set -euo pipefail
cd "$(dirname "$0")/.."
tag=${1:-live}
image=ghcr.io/srinjaykapri7/text2sql-agent-api

main() {
  docker pull -q "$image:$tag"
  # Use the files of exactly the commit this image was built from, not whatever is newest on main.
  local commit
  commit=$(docker inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image:$tag")
  git fetch -q origin
  git checkout -q --detach "$commit"
  echo "deploying $(git log -1 --format='%h %s')"
  export API_TAG=$commit
  docker tag "$image:$tag" "$image:$commit"

  # First time only: the public Olist dataset (no login needed)
  if [ ! -e data/raw/olist_orders_dataset.csv ]; then
    mkdir -p data/raw
    curl -fsSL --retry 3 --max-time 600 -o /tmp/olist.zip \
      https://www.kaggle.com/api/v1/datasets/download/olistbr/brazilian-ecommerce
    unzip -q -o /tmp/olist.zip -d data/raw
    rm /tmp/olist.zip
  fi
  chmod -R a+rX data db deploy         # the containers run as another user

  # Setup rebuilds the views (03) and adds row-level security again a moment later (06).
  # Nobody may ask questions in between, so the API is stopped first.
  docker compose stop api
  docker compose run --rm setup        # data (if missing) → roles + RLS → index. Never deletes data.
  docker compose up -d --remove-orphans --wait
  docker image prune -af > /dev/null    # old versions: the disk is small, and GitHub still has them
  docker compose ps --format 'table {{.Name}}\t{{.Status}}'

  local host
  host=$(sed -n 's/^SITE_HOST=//p' .env)
  curl -fsS --retry 12 --retry-delay 5 --retry-all-errors "https://$host/health" && echo "  ← https://$host is live"
}
main                                   # a function: bash has read it all before git swaps this file
exit
