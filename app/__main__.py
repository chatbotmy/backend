"""Menjalankan server: python -m app"""

import uvicorn

from app.core.config import get_settings

settings = get_settings()
uvicorn.run(
    "app.main:app",
    host=settings.app_host,
    port=settings.app_port,
    reload=not settings.is_production,
    proxy_headers=False,
    server_header=False,
)
