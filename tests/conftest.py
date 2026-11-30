"""Fixture bersama. Seluruh test memakai database terpisah berakhiran _test."""

import os
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import URL, Engine, create_engine
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import get_settings
from app.core.database import get_db
from app.main import app
from app.seed import seed

TEST_PASSWORD = "Rahasia123"  # noqa: S105


@pytest.fixture(autouse=True)
def fast_bcrypt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(security, "BCRYPT_ROUNDS", 4)


@pytest.fixture(scope="session")
def database_url() -> URL:
    name = os.environ.get("TEST_POSTGRES_DB", "chatbot_test")
    # Fixture di bawah menghapus seluruh tabel, jadi nama database dijaga ketat.
    assert name.endswith("_test"), "Database test wajib berakhiran _test"
    return get_settings().database_url.set(database=name)


@pytest.fixture(scope="session")
def alembic_config(database_url: URL) -> Config:
    config = Config("alembic.ini")
    config.attributes["database_url"] = database_url
    return config


@pytest.fixture(scope="session")
def engine(database_url: URL, alembic_config: Config) -> Iterator[Engine]:
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    engine = create_engine(database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    """Setiap test berjalan di transaksi yang selalu dibatalkan."""
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()


@pytest.fixture
def seeded(db: Session) -> Session:
    seed(db, TEST_PASSWORD)
    return db


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def login(seeded: Session, client: TestClient):
    """Login lewat API. Cookie tersimpan di client."""

    def _login(username: str, password: str = TEST_PASSWORD):
        return client.post("/api/login", json={"username": username, "password": password})

    return _login
