#!/bin/sh
set -e

mkdir -p "${JADWAL_DATA_DIR:-/app/data}"

if [ ! -s "${JADWAL_DB:-/app/data/jadwal_ajar_sman1jepara.db}" ]; then
    echo "[entrypoint] database belum ada, inisialisasi dari schema.sql..."
    python /app/scripts/init_db.py
fi

exec "$@"
