import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import hash_password, is_valid_password, verify_password
from app.models import DocumentClassification, Role, RolePermission, User, UserType
from app.seed import CLASSIFICATIONS, ROLES, USERS, check_allowed, seed
from tests.conftest import TEST_PASSWORD


def counts(db: Session) -> list[int]:
    tables = (DocumentClassification, Role, RolePermission, User)
    return [db.scalar(select(func.count()).select_from(table)) for table in tables]


def permissions(db: Session, role_name: str) -> set[str]:
    role = db.scalars(select(Role).where(Role.role_name == role_name)).one()
    return {c.name for c in role.permissions}


def test_jumlah_data_awal(seeded: Session) -> None:
    expected_permissions = sum(len(p) for _, _, p in ROLES)
    assert counts(seeded) == [len(CLASSIFICATIONS), len(ROLES), expected_permissions, len(USERS)]


def test_seed_dua_kali_tidak_menduplikasi(seeded: Session) -> None:
    before = counts(seeded)
    seed(seeded, TEST_PASSWORD)
    assert counts(seeded) == before


def test_seed_ulang_tidak_mengembalikan_izin_yang_dicabut(seeded: Session) -> None:
    role = seeded.scalars(select(Role).where(Role.role_name == "Finance")).one()
    role.permissions = [c for c in role.permissions if c.name != "Finance"]
    seeded.flush()
    seed(seeded, TEST_PASSWORD)
    assert permissions(seeded, "Finance") == {"Public"}


@pytest.mark.parametrize(("role_name", "expected"), [(r, set(p)) for r, _, p in ROLES])
def test_matriks_izin(seeded: Session, role_name: str, expected: set[str]) -> None:
    assert permissions(seeded, role_name) == expected


def test_hanya_ceo_punya_confidential(seeded: Session) -> None:
    owners = {name for name, _, _ in ROLES if "Confidential" in permissions(seeded, name)}
    assert owners == {"CEO"}


def test_admin_dan_auditor_tanpa_role(seeded: Session) -> None:
    users = seeded.scalars(select(User).where(User.user_type != UserType.KARYAWAN)).all()
    assert len(users) == 2
    assert all(user.role_id is None for user in users)


def test_password_disimpan_sebagai_hash(seeded: Session) -> None:
    for user in seeded.scalars(select(User)):
        assert user.password_hash != TEST_PASSWORD
        assert verify_password(TEST_PASSWORD, user.password_hash)


def test_username_seed_lolos_aturan_frontend() -> None:
    import re

    assert all(re.fullmatch(r"[a-zA-Z0-9_]{4,15}", user[0]) for user in USERS)


def test_seed_menolak_password_lemah(db: Session) -> None:
    with pytest.raises(ValueError, match="SEED_PASSWORD"):
        seed(db, "user123")
    assert counts(db) == [0, 0, 0, 0]


@pytest.mark.parametrize(
    ("password", "valid"),
    [
        ("Rahasia123", True),
        ("abcdefg1", True),
        ("abcdef1", False),
        ("hanyahurufaja", False),
        ("12345678", False),
        ("Rahasia 123", False),
        ("Rahasia123\n", False),
        ("a1" * 36, True),
        ("a1" * 36 + "a", False),
    ],
)
def test_aturan_password(password: str, valid: bool) -> None:
    assert is_valid_password(password) is valid


def test_password_salah_atau_terlalu_panjang_ditolak() -> None:
    password_hash = hash_password("a1" * 36)
    assert verify_password("a1" * 36, password_hash)
    assert not verify_password("Salah1234", password_hash)
    assert not verify_password("a1" * 36 + "x", password_hash)


def test_cost_bcrypt_produksi(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    assert hash_password("Rahasia123").startswith("$2b$12$")


SEED_SETTINGS = {"_env_file": None, "postgres_password": "x", "jwt_secret": "x" * 32}


@pytest.mark.parametrize(
    ("env", "password", "argv", "message"),
    [
        ("development", None, [], "SEED_PASSWORD belum diisi"),
        ("production", "Panjang1234567890", [], "--allow-production"),
        ("production", "Pendek123", ["--allow-production"], "minimal 16 karakter"),
    ],
)
def test_seed_ditolak(env, password, argv, message):
    settings = Settings(
        **SEED_SETTINGS,
        app_env=env,
        seed_password=password,
        app_db_user="scca_api",
        app_db_password="sandi-api",  # noqa: S106
    )
    with pytest.raises(SystemExit, match=message):
        check_allowed(settings, argv)


@pytest.mark.parametrize(
    ("env", "password", "argv"),
    [
        ("development", "Rahasia123", []),
        ("production", "Panjang1234567890", ["--allow-production"]),
    ],
)
def test_seed_diizinkan(env, password, argv):
    settings = Settings(
        **SEED_SETTINGS,
        app_env=env,
        seed_password=password,
        app_db_user="scca_api",
        app_db_password="sandi-api",  # noqa: S106
    )
    check_allowed(settings, argv)
