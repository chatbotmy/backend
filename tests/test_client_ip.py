"""IP klien di belakang reverse proxy tepercaya."""

from ipaddress import ip_network

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.client_ip import resolve
from app.core.config import get_settings
from app.core.database import get_db
from app.main import app
from app.models import AuditLog
from tests.test_config import from_file

PROXIES = [ip_network("10.0.0.0/8"), ip_network("::1/128")]


@pytest.mark.parametrize(
    ("peer", "forwarded", "expected"),
    [
        (None, [], "unknown"),
        ("testclient", ["203.0.113.7"], "testclient"),
        ("192.0.2.1", ["203.0.113.7"], "192.0.2.1"),
        ("10.0.0.2", [], "10.0.0.2"),
        ("10.0.0.2", ["203.0.113.7"], "203.0.113.7"),
        ("10.0.0.2", [" 203.0.113.7 "], "203.0.113.7"),
        ("10.0.0.2", ["1.1.1.1, 203.0.113.7"], "203.0.113.7"),
        ("10.0.0.2", ["203.0.113.7, 10.0.0.9"], "203.0.113.7"),
        ("10.0.0.2", ["1.1.1.1", "203.0.113.7"], "203.0.113.7"),
        ("10.0.0.2", ["10.0.0.3"], "10.0.0.3"),
        ("10.0.0.2", ["10.0.0.4, 10.0.0.3"], "10.0.0.4"),
        ("10.0.0.2", ["203.0.113.7, bukan-ip"], "10.0.0.2"),
        ("10.0.0.2", ["203.0.113.7, 10.0.0.9, bukan-ip"], "10.0.0.2"),
        ("10.0.0.2", ["bukan-ip, 203.0.113.7"], "203.0.113.7"),
        ("10.0.0.2", ["10.0.0.9, bukan-ip"], "10.0.0.2"),
        ("10.0.0.2", ["bukan-ip, 10.0.0.9"], "10.0.0.9"),
        ("10.0.0.2", ["203.0.113.7:4321"], "10.0.0.2"),
        ("::1", ["2001:db8::1"], "2001:db8::1"),
        ("10.0.0.2", ["x" * 100], "10.0.0.2"),
    ],
)
def test_resolve(peer, forwarded, expected):
    assert resolve(peer, forwarded, PROXIES) == expected


def test_tanpa_proxy_tepercaya_header_diabaikan():
    assert resolve("10.0.0.2", ["203.0.113.7"], []) == "10.0.0.2"


def test_alamat_panjang_dipotong():
    assert resolve("y" * 60, [], PROXIES) == "y" * 45


@pytest.fixture
def proxied(db, monkeypatch):
    def _client(proxies):
        monkeypatch.setattr(get_settings(), "trusted_proxies", proxies)
        app.dependency_overrides[get_db] = lambda: db
        return TestClient(app, client=("10.0.0.2", 50000))

    yield _client
    app.dependency_overrides.clear()


def failed_login_ip(db, client, headers):
    body = {"username": "hantu", "password": "salah123A"}
    assert client.post("/api/login", json=body, headers=headers).status_code == 401
    return db.scalar(select(AuditLog.ip_address).order_by(AuditLog.log_id.desc()))


@pytest.mark.parametrize(
    ("proxies", "expected"),
    [(PROXIES, "203.0.113.7"), ([], "10.0.0.2")],
)
def test_ip_di_audit(proxied, db, proxies, expected):
    client = proxied(proxies)
    headers = {"X-Forwarded-For": "1.1.1.1, 203.0.113.7"}
    assert failed_login_ip(db, client, headers) == expected


def test_konfigurasi_dari_env(tmp_path):
    settings = from_file(tmp_path, 'TRUSTED_PROXIES=["10.0.0.0/8","127.0.0.1"]\n')
    assert [str(network) for network in settings.trusted_proxies] == ["10.0.0.0/8", "127.0.0.1/32"]


def test_konfigurasi_tidak_valid(tmp_path):
    with pytest.raises(ValueError, match="trusted_proxies"):
        from_file(tmp_path, 'TRUSTED_PROXIES=["bukan-jaringan"]\n')
