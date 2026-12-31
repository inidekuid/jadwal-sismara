#!/usr/bin/env bash
# Cutover sekali-jalan dari layanan systemd lama ke container Docker.
# Jalankan di server: ./deploy/cutover-from-systemd.sh
set -euo pipefail
cd "$(dirname "$0")/.."

if systemctl is-active --quiet sismara-jadwal.service 2>/dev/null; then
    echo "[cutover] menghentikan layanan systemd sismara-jadwal..."
    sudo systemctl disable --now sismara-jadwal.service
fi

mkdir -p data
if [ -f jadwal_ajar_sman1jepara.db ]; then
    echo "[cutover] menyalin database live ke data/ (sqlite backup API)..."
    python3 - <<'PY'
import sqlite3
src = sqlite3.connect('jadwal_ajar_sman1jepara.db')
dst = sqlite3.connect('data/jadwal_ajar_sman1jepara.db')
src.backup(dst)
dst.close()
src.close()
PY
fi

if id -u 1000 >/dev/null 2>&1; then
    sudo chown -R 1000:1000 data
fi

if [ -f .env ]; then
    set -a
    # shellcheck disable=SC1091
    . ./.env
    set +a
fi

docker compose pull jadwal || true
docker compose up -d --remove-orphans jadwal
sleep 2
docker compose ps
curl -fsS "http://127.0.0.1:${JADWAL_PORT:-5000}/healthz" && echo
echo "[cutover] selesai."
