from collections.abc import Iterator

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.main import app


def test_health_online(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"database": "Online"}


def test_health_offline_tanpa_membocorkan_detail() -> None:
    def broken_db() -> Iterator[Session]:
        # Port 1 tidak pernah melayani PostgreSQL.
        engine = create_engine("postgresql+psycopg://rahasia:rahasia@127.0.0.1:1/x")
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = broken_db
    try:
        response = TestClient(app).get("/api/health")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 503
    assert response.json() == {"database": "Offline"}


def test_dokumentasi_api_tersedia(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    assert "/api/health" in client.get("/openapi.json").json()["paths"]
