"""UC-01 Login, UC-02 Logout, UC-03 Verifikasi autentikasi."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import func, select, update

from app.core.config import Settings, get_settings
from app.core.dependencies import COOKIE_NAME
from app.core.tokens import ALGORITHM, AUDIENCE, ISSUER, hash_token
from app.models import AuditLog, AuditStatus, User, UserSession
from tests.conftest import TEST_PASSWORD

LOGIN_FAILED = {"message": "Login gagal, username atau password salah."}


def get_user(db, username="karyawan_user"):
    return db.scalars(select(User).where(User.username == username)).one()


def sessions(db):
    return db.scalars(select(UserSession).order_by(UserSession.created_at)).all()


def logs(db, action):
    return db.scalars(
        select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.log_id)
    ).all()


@pytest.mark.parametrize(
    ("username", "role", "role_type", "initial", "redirect"),
    [
        ("karyawan_user", "Finance", "user", "AR", "/chat"),
        ("super_admin", "System Administrator", "admin", "BS", "/admin/metrics"),
        ("auditor_int", "Auditor Kepatuhan", "auditor", "SN", "/audit/logs"),
    ],
)
def test_login_tiga_aktor(login, username, role, role_type, initial, redirect):
    response = login(username)
    body = response.json()
    assert response.status_code == 200
    assert body["redirectTo"] == redirect
    assert body["user"]["username"] == username
    assert body["user"]["role"] == role
    assert body["user"]["roleType"] == role_type
    assert body["user"]["initial"] == initial


def test_respons_tidak_memuat_token_atau_hash(login, client):
    response = login("karyawan_user")
    assert client.cookies[COOKIE_NAME] not in response.text
    assert "password" not in response.text.lower()
    assert "$2b$" not in response.text


def test_cookie_aman(login):
    cookie = login("karyawan_user").headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "max-age=3600" in cookie
    assert "; secure" not in cookie


def test_cookie_secure_di_production(seeded, client, monkeypatch):
    monkeypatch.setattr(get_settings(), "app_env", "production")
    monkeypatch.setattr(get_settings(), "app_origins", ["https://scca.test"])
    response = client.post(
        "/api/login",
        json={"username": "karyawan_user", "password": TEST_PASSWORD},
        headers={"Origin": "https://scca.test"},
    )
    assert "; secure" in response.headers["set-cookie"].lower()


def test_database_hanya_menyimpan_hash_token(login, client, seeded):
    login("karyawan_user")
    token = client.cookies[COOKIE_NAME]
    (session,) = sessions(seeded)
    assert session.token_hash == hash_token(token)
    assert session.token_hash != token
    assert session.expires_at - session.created_at < timedelta(minutes=61)


def test_username_di_trim_dan_tidak_peka_huruf_besar(login):
    assert login("  Karyawan_USER ").status_code == 200


def test_login_mencatat_waktu_tanpa_mengubah_updated_at(login, seeded):
    before = datetime(2020, 1, 1, tzinfo=UTC)
    seeded.execute(update(User).where(User.username == "karyawan_user").values(updated_at=before))
    login("karyawan_user")
    user = get_user(seeded)
    seeded.refresh(user)
    assert user.last_login_at is not None
    assert user.updated_at == before


@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("tidak_ada", TEST_PASSWORD),
        ("karyawan_user", "Salah1234"),
        ("karyawan_user", TEST_PASSWORD.lower()),
        ("karyawan_user", TEST_PASSWORD + " "),
        ("karyawan_user", "x" * 1024),
        ("' OR 1=1 --", TEST_PASSWORD),
    ],
)
def test_kredensial_salah_mendapat_pesan_sama(login, seeded, username, password):
    response = login(username, password)
    assert response.status_code == 401
    assert response.json() == LOGIN_FAILED
    assert "set-cookie" not in response.headers
    assert sessions(seeded) == []


@pytest.mark.parametrize("values", [{"is_active": False}, {"deleted_at": func.now()}])
def test_akun_nonaktif_atau_terhapus_ditolak_dengan_pesan_sama(login, seeded, values):
    seeded.execute(update(User).where(User.username == "karyawan_user").values(**values))
    response = login("karyawan_user")
    assert response.status_code == 401
    assert response.json() == LOGIN_FAILED


@pytest.mark.parametrize("username", ["tidak_ada", "karyawan_user"])
def test_hash_selalu_diperiksa(login, monkeypatch, username):
    from app.services import auth_service

    calls = []
    monkeypatch.setattr(auth_service, "verify_password", lambda *a: calls.append(a) or False)
    login(username)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"username": "", "password": "Rahasia-Input1"},
        {"username": "   ", "password": "Rahasia-Input1"},
        {"username": "karyawan_user", "password": ""},
        {"username": "a" * 101, "password": "Rahasia-Input1"},
        {"username": "karyawan_user", "password": "x" * 1025},
        {"username": "a\x00b", "password": "Rahasia-Input1"},
        {"username": ["a"], "password": "Rahasia-Input1"},
        {"username": "karyawan_user", "password": {"a": "Rahasia-Input1"}},
    ],
)
def test_input_tidak_valid_ditolak_tanpa_mengulang_isi(login, client, body):
    response = client.post("/api/login", json=body)
    assert response.status_code == 422
    assert set(response.json()) == {"message", "fields"}
    assert "Rahasia-Input1" not in response.text


@pytest.mark.parametrize("field", ["username", "password"])
def test_surrogate_tunggal_tidak_menjadi_galat_server(login, client, field):
    raw = '{"username": "karyawan_user", "password": "Rahasia123"}'
    value = "karyawan_user" if field == "username" else "Rahasia123"
    response = client.post(
        "/api/login",
        content=raw.replace(f'"{value}"', '"\\ud800"'),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code in (401, 422)


def test_json_rusak_ditolak(client):
    response = client.post("/api/login", content="{", headers={"Content-Type": "application/json"})
    assert response.status_code == 422


def test_me(login, client):
    expected = login("karyawan_user").json()["user"]
    response = client.get("/api/me")
    assert response.status_code == 200
    assert response.json() == expected
    assert response.headers["cache-control"] == "no-store"


def test_me_tanpa_login(client):
    assert client.get("/api/me").status_code == 401


def make_token(user_id, session_id, secret=None, algorithm=ALGORITHM, **overrides):
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "jti": str(session_id),
        "iat": now,
        "exp": now + timedelta(hours=1),
        "iss": ISSUER,
        "aud": AUDIENCE,
    } | overrides
    payload = {k: v for k, v in payload.items() if v is not None}
    key = secret or get_settings().jwt_secret.get_secret_value()
    return jwt.encode(payload, None if algorithm == "none" else key, algorithm)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"secret": "kunci-lain-yang-panjangnya-cukup-32-karakter"},
        {"algorithm": "none"},
        {"algorithm": "HS512"},
        {"exp": datetime(2020, 1, 1, tzinfo=UTC)},
        {"exp": None},
        {"iss": "lain"},
        {"aud": "lain"},
        {"jti": "bukan-uuid"},
        {"jti": None},
        {"sub": "bukan-uuid"},
    ],
)
def test_token_tidak_sah_ditolak(login, client, seeded, kwargs):
    login("karyawan_user")
    (session,) = sessions(seeded)
    token = make_token(session.user_id, session.session_id, **kwargs)
    # Hash disamakan agar yang diuji benar-benar pemeriksaan JWT.
    session.token_hash = hash_token(token)
    seeded.flush()
    client.cookies.clear()
    client.cookies.set(COOKIE_NAME, token)
    assert client.get("/api/me").status_code == 401


def test_token_sah_buatan_test_diterima(login, client, seeded):
    """Pembanding: membuktikan penolakan di atas bukan karena cara test membuat token."""
    login("karyawan_user")
    (session,) = sessions(seeded)
    token = make_token(session.user_id, session.session_id)
    session.token_hash = hash_token(token)
    seeded.flush()
    client.cookies.clear()
    client.cookies.set(COOKIE_NAME, token)
    assert client.get("/api/me").status_code == 200


def test_token_sah_dengan_hash_berbeda_ditolak(login, client, seeded):
    login("karyawan_user")
    (session,) = sessions(seeded)
    session.token_hash = "lain"  # noqa: S105
    seeded.flush()
    assert client.get("/api/me").status_code == 401


def test_token_pengguna_lain_untuk_sesi_ini_ditolak(login, client, seeded):
    login("karyawan_user")
    (session,) = sessions(seeded)
    token = make_token(get_user(seeded, "super_admin").user_id, session.session_id)
    session.token_hash = hash_token(token)
    seeded.flush()
    client.cookies.clear()
    client.cookies.set(COOKIE_NAME, token)
    assert client.get("/api/me").status_code == 401


def test_token_tanpa_sesi_di_database_ditolak(login, client, seeded):
    token = make_token(get_user(seeded).user_id, uuid.uuid4())
    client.cookies.set(COOKIE_NAME, token)
    assert client.get("/api/me").status_code == 401


@pytest.mark.parametrize("token", ["", "sampah", "a.b.c", "x" * 5000])
def test_cookie_sampah_ditolak(client, token):
    response = client.get("/api/me", headers={"Cookie": f"{COOKIE_NAME}={token}"})
    assert response.status_code == 401


def test_sesi_kedaluwarsa_di_database_ditolak(login, client, seeded):
    login("karyawan_user")
    (session,) = sessions(seeded)
    session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    seeded.flush()
    assert client.get("/api/me").status_code == 401


@pytest.mark.parametrize("values", [{"is_active": False}, {"deleted_at": func.now()}])
def test_akun_dinonaktifkan_langsung_kehilangan_akses(login, client, seeded, values):
    login("karyawan_user")
    seeded.execute(update(User).where(User.username == "karyawan_user").values(**values))
    assert client.get("/api/me").status_code == 401


def test_logout_mencabut_sesi_dan_token_lama_ditolak(login, client, seeded):
    login("karyawan_user")
    token = client.cookies[COOKIE_NAME]
    response = client.post("/api/logout")
    assert response.status_code == 200
    assert COOKIE_NAME not in client.cookies

    client.cookies.set(COOKIE_NAME, token)
    assert client.get("/api/me").status_code == 401
    (session,) = sessions(seeded)
    seeded.refresh(session)
    assert session.revoked_at is not None


def test_logout_hanya_mencabut_sesi_sendiri(login, client):
    login("karyawan_user")
    first = client.cookies[COOKIE_NAME]
    client.cookies.clear()
    login("karyawan_user")
    client.post("/api/logout")
    client.cookies.set(COOKIE_NAME, first)
    assert client.get("/api/me").status_code == 200


def test_login_ulang_mencabut_sesi_lama_di_browser_yang_sama(login, client):
    login("karyawan_user")
    first = client.cookies[COOKIE_NAME]
    login("super_admin")
    assert client.get("/api/me").json()["username"] == "super_admin"
    client.cookies.clear()
    client.cookies.set(COOKIE_NAME, first)
    assert client.get("/api/me").status_code == 401


def test_logout_tanpa_login(client):
    assert client.post("/api/logout").status_code == 401


def test_audit_login_dan_logout(login, client, seeded):
    login("karyawan_user", "Salah1234")
    login("karyawan_user")
    client.post("/api/logout")
    failed, success = logs(seeded, "LOGIN_ATTEMPT")
    (logout,) = logs(seeded, "LOGOUT")
    user_id = get_user(seeded).user_id

    assert (failed.status, failed.user_id) == (AuditStatus.GAGAL, None)
    assert failed.username_snapshot == "karyawan_user"
    assert (success.status, success.user_id) == (AuditStatus.BERHASIL, user_id)
    assert (logout.status, logout.user_id) == (AuditStatus.BERHASIL, user_id)
    assert all(log.ip_address == "testclient" for log in (failed, success, logout))


def test_audit_tidak_memuat_password(login, seeded):
    login("karyawan_user", "SandiUnik999")
    for log in seeded.scalars(select(AuditLog)):
        assert "SandiUnik999" not in f"{log.detail}{log.username_snapshot}{log.documents}"


def test_x_forwarded_for_diabaikan(login, client, seeded):
    client.post(
        "/api/login",
        json={"username": "x", "password": "y"},
        headers={"X-Forwarded-For": "9.9.9.9"},
    )
    assert logs(seeded, "LOGIN_ATTEMPT")[0].ip_address == "testclient"


def test_jwt_secret_pendek_ditolak():
    with pytest.raises(ValueError, match="jwt_secret"):
        Settings(postgres_password="x", jwt_secret="x" * 31, _env_file=None)  # noqa: S106


def test_login_dan_logout_tersimpan_permanen(login, client, seeded):
    """Rollback setelah request membuktikan perubahan sudah di-commit."""
    login("karyawan_user")
    seeded.rollback()
    assert client.get("/api/me").status_code == 200

    token = client.cookies[COOKIE_NAME]
    client.post("/api/logout")
    seeded.rollback()
    client.cookies.set(COOKIE_NAME, token)
    assert client.get("/api/me").status_code == 401
