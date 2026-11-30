"""Konfigurasi Alembic. URL diambil dari Settings, bukan dari alembic.ini."""

from alembic import context
from sqlalchemy import create_engine

from app.core.config import get_settings
from app.models import Base

if context.is_offline_mode():
    raise SystemExit("Migrasi offline tidak didukung.")

# Test memberikan koneksinya sendiri lewat config.attributes.
url = context.config.attributes.get("database_url") or get_settings().database_url
engine = create_engine(url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
