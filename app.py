# -*- coding: utf-8 -*-
"""Shim kompatibilitas: jalankan `python app.py` seperti sebelumnya.

Kode aplikasi sesungguhnya ada di `src/jadwal_app/web.py`.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = str(ROOT / "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from jadwal_app import web as _web  # noqa: E402

if __name__ == "__main__":
    _web.init_db()
    _web.app.run(debug=False, use_reloader=False)

# Pertahankan perilaku lama `import app` (termasuk patch DB_PATH di tes).
sys.modules[__name__] = _web
