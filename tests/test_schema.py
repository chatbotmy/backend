from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect, text

from app.models import Base


def test_migrasi_membuat_14_tabel(engine: Engine) -> None:
    tables = set(inspect(engine).get_table_names()) - {"alembic_version"}
    assert tables == set(Base.metadata.tables)
    assert len(tables) == 14


def test_model_sama_dengan_migrasi(engine: Engine, alembic_config: Config) -> None:
    command.check(alembic_config)


def test_embedding_768_dimensi(engine: Engine) -> None:
    with engine.connect() as connection:
        column_type = connection.scalar(
            text(
                "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
                "WHERE attrelid = 'document_chunks'::regclass AND attname = 'embedding'"
            )
        )
    assert column_type == "vector(768)"


def test_downgrade_bersih(engine: Engine, alembic_config: Config) -> None:
    command.downgrade(alembic_config, "base")
    try:
        assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
        assert inspect(engine).get_enums() == []
    finally:
        command.upgrade(alembic_config, "head")
