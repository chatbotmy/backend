"""Menjalankan server: python -m app"""

import uvicorn

from app.core.config import get_settings

uvicorn.run(
    "app.main:app",
    host="127.0.0.1",
    port=8001,
    reload=not get_settings().is_production,
    # X-Forwarded-For dapat dipalsukan klien, padahal IP dipakai pada audit dan batas login.
    proxy_headers=False,
)
