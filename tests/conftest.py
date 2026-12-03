"""Fixture bersama. Seluruh test memakai database terpisah berakhiran _test."""

import os
import re
import secrets
import uuid
import zlib
from collections.abc import Iterator

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import URL, Engine, create_engine, select
from sqlalchemy.orm import Session

from app import db_roles
from app.core import security
from app.core.config import get_settings
from app.core.database import get_db
from app.main import app
from app.models import AuditLog, AuditStatus
from app.seed import seed
from app.services import embedding, indexing_service, llm_client
from tests.audit_rows import add, at

TEST_PASSWORD = "Rahasia123"  # noqa: S105
APP_TEST_ROLE = "scca_app_test"


@pytest.fixture(autouse=True)
def fast_bcrypt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(security, "BCRYPT_ROUNDS", 4)


@pytest.fixture(autouse=True)
def storage(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """Test tidak pernah menulis ke folder penyimpanan yang sebenarnya."""
    directory = tmp_path / "documents"
    monkeypatch.setattr(get_settings(), "document_storage_dir", directory)
    return directory


@pytest.fixture(scope="session")
def database_url() -> URL:
    name = os.environ.get("TEST_POSTGRES_DB", "chatbot_test")
    assert name.endswith("_test"), "Database test wajib berakhiran _test"
    return get_settings().owner_database_url.set(database=name)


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


@pytest.fixture(scope="session")
def app_database_url(engine: Engine, database_url: URL) -> URL:
    """Test memakai role terbatas yang sama dengan aplikasi, bukan pemilik database."""
    password = secrets.token_urlsafe(24)
    db_roles.ensure_login_role(engine, APP_TEST_ROLE, password)
    return database_url.set(username=APP_TEST_ROLE, password=password)


@pytest.fixture(scope="session")
def app_engine(app_database_url: URL) -> Iterator[Engine]:
    engine = create_engine(app_database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def db(app_engine: Engine) -> Iterator[Session]:
    """Setiap test berjalan di transaksi yang selalu dibatalkan."""
    with app_engine.connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()


@pytest.fixture
def owner_db(engine: Engine) -> Iterator[Session]:
    """Sesi pemilik database, untuk menguji pertahanan yang tidak bergantung pada hak akses."""
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            seed(session, TEST_PASSWORD)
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


@pytest.fixture
def admin(login, client: TestClient) -> TestClient:
    login("super_admin")
    return client


@pytest.fixture
def audit(db: Session):
    """Mengambil satu-satunya catatan audit untuk suatu aksi."""

    def _audit(action: str) -> AuditLog:
        (log,) = db.scalars(select(AuditLog).where(AuditLog.action == action))
        assert log.username_snapshot == "super_admin"
        assert log.ip_address == "testclient"
        assert log.status == "BERHASIL"
        return log

    return _audit


@pytest.fixture
def real_engine(
    engine: Engine, app_engine: Engine, database_url: URL, app_database_url: URL
) -> Iterator[Engine]:
    """Salinan database test sekali pakai, karena audit_logs tidak bisa dibersihkan."""
    name = f"scca_{uuid.uuid4().hex[:12]}_test"
    engine.dispose()
    app_engine.dispose()
    admin = create_engine(database_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.exec_driver_sql(f'CREATE DATABASE "{name}" TEMPLATE "{database_url.database}"')
    copy = create_engine(app_database_url.set(database=name))
    yield copy
    copy.dispose()
    with admin.connect() as connection:
        connection.exec_driver_sql(f'DROP DATABASE "{name}" WITH (FORCE)')
    admin.dispose()


@pytest.fixture
def real_login(real_engine: Engine):
    """Setiap request memakai koneksi sendiri, seperti saat aplikasi berjalan."""
    with Session(real_engine) as db:
        seed(db, TEST_PASSWORD)
        db.commit()

    def sessions() -> Iterator[Session]:
        with Session(real_engine) as db:
            yield db

    app.dependency_overrides[get_db] = sessions
    with TestClient(app) as client:
        app.dependency_overrides[indexing_service.get_index_engine] = lambda: real_engine

        def _login(username: str) -> TestClient:
            client.post("/api/login", json={"username": username, "password": TEST_PASSWORD})
            return client

        yield _login
        indexing_service.wait_for_jobs()
    app.dependency_overrides.clear()


@pytest.fixture
def real_client(real_login) -> TestClient:
    return real_login("karyawan_user")


class FakeEmbedder:
    """Embedding tiruan berbasis kata, agar test tidak memuat model 1 GB."""

    model_name = "uji/kata"

    def count_tokens(self, text: str) -> int:
        return len(text.split())

    def embed(self, texts):
        return [self.vector(text) for text in texts]

    @staticmethod
    def vector(text: str) -> list[float]:
        values = [0.0] * 768
        values[0] = 0.001
        for word in re.findall(r"\w+", text.lower()):
            values[zlib.crc32(word.encode()) % 767 + 1] += 1.0
        norm = sum(value * value for value in values) ** 0.5
        return [value / norm for value in values]


@pytest.fixture(autouse=True)
def fake_embedder(monkeypatch: pytest.MonkeyPatch) -> FakeEmbedder:
    fake = FakeEmbedder()
    app.dependency_overrides[embedding.get_embedder] = lambda: fake
    yield fake
    app.dependency_overrides.pop(embedding.get_embedder, None)


@pytest.fixture(autouse=True)
def no_index_engine():
    """Indeks memakai koneksi sendiri, sehingga hanya boleh diuji dengan real_engine."""

    def forbidden():
        raise AssertionError("Gunakan fixture real_login untuk menguji indeks")

    app.dependency_overrides.setdefault(indexing_service.get_index_engine, forbidden)
    yield
    app.dependency_overrides.pop(indexing_service.get_index_engine, None)


class FakeLlm:
    """LLM tiruan. Jaringan sungguhan tidak pernah dipakai di test."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.responses: list[httpx.Response] = []

    def reply(self, content: str, status: int = 200) -> None:
        body = {"choices": [{"message": {"content": content}}]}
        self.responses.append(httpx.Response(status, json=body))

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if not self.responses:
            raise AssertionError("LLM dipanggil tanpa jawaban yang disiapkan")
        return self.responses.pop(0)


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch: pytest.MonkeyPatch) -> FakeLlm:
    fake = FakeLlm()
    monkeypatch.setattr(get_settings(), "llm_api_key", SecretStr("kunci-uji-rahasia"))
    monkeypatch.setattr(llm_client, "get_transport", lambda: httpx.MockTransport(fake.handle))
    return fake


@pytest.fixture
def logs(seeded):
    rows = [
        add(
            seeded,
            "QUERY",
            AuditStatus.BERHASIL,
            at(1),
            username="karyawan_user",
            detail="Cara mengajukan cuti?",
            ip="10.0.0.1",
            documents=["Panduan.pdf"],
        ),
        add(
            seeded,
            "LOGIN_ATTEMPT",
            AuditStatus.GAGAL,
            at(2),
            username="hantu",
            detail="Username atau password salah",
            ip="10.0.0.9",
        ),
        add(
            seeded,
            "QUERY",
            AuditStatus.WARNING,
            at(3),
            username="lia_umum",
            detail="Diskon 50% untuk_semua",
            ip="10.0.0.2",
        ),
        add(
            seeded,
            "ACCESS_DENIED",
            AuditStatus.GAGAL,
            at(4),
            username="karyawan_user",
            detail="GET /api/admin/users",
            ip="10.0.0.1",
        ),
        add(
            seeded,
            "QUERY",
            AuditStatus.BERHASIL,
            at(4),
            username="maya_hr",
            detail="Jadwal gajian",
            ip="10.0.0.3",
        ),
    ]
    return rows


@pytest.fixture
def auditor(login, client):
    login("auditor_int")
    return client
