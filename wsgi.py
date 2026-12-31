# -*- coding: utf-8 -*-
"""Entry point WSGI untuk produksi (gunicorn/waitress)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = str(ROOT / "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from jadwal_app.web import app, init_db  # noqa: E402

init_db()

__all__ = ["app"]
