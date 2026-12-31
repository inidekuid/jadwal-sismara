#!/bin/sh
# Deploy manual di server: tarik image terbaru dari GHCR lalu jalankan ulang container.
set -e
cd "$(dirname "$0")/.."

if [ -n "$GHCR_TOKEN" ]; then
    echo "$GHCR_TOKEN" | docker login ghcr.io -u "${GHCR_USERNAME:-inidekuid}" --password-stdin
fi

docker compose pull jadwal
docker compose up -d --remove-orphans jadwal
docker image prune -f
docker compose ps
