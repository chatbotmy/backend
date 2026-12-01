"""Pengelolaan akun karyawan."""

import pytest
from sqlalchemy import func, select, update

from app.models import Role, User

URL = "/api/admin/users"
EMPLOYEES = [
    "Ahmad Rizki",
    "Alexander Hartanto",
    "Bagus Pratama",
    "Eko Prasetyo",
    "Lia Anggraini",
    "Maya Melinda",
]


def get_user(db, username="karyawan_user"):
    return db.scalar(
        select(User).where(User.username == username).execution_options(populate_existing=True)
    )


def role_id(db, name="Finance"):
    return db.scalar(select(Role.role_id).where(Role.role_name == name))


def found(client, **params):
    body = client.get(URL, params=params).json()
    assert body["total"] == len(body["items"])
    return [item["name"] for item in body["items"]]


def test_daftar_hanya_berisi_karyawan(admin, seeded):
    assert found(admin) == EMPLOYEES
    item = admin.get(URL).json()["items"][0]
    user = get_user(seeded)
    assert item == {
        "userId": str(user.user_id),
        "name": "Ahmad Rizki",
        "username": "karyawan_user",
        "email": "ahmad.r@company.com",
        "roleId": role_id(seeded),
        "role": "Finance",
        "department": "Finance",
        "status": "Aktif",
        "joinDate": item["joinDate"],
        "lastLoginAt": None,
        "initial": "AR",
    }


@pytest.mark.parametrize(
    ("search", "expected"),
    [
        ("ahmad", ["Ahmad Rizki"]),
        ("HARTANTO", ["Alexander Hartanto"]),
        ("MAYA_HR", ["Maya Melinda"]),
        ("bagus.p@", ["Bagus Pratama"]),
        ("operasional", ["Lia Anggraini"]),
        ("  eko  ", ["Eko Prasetyo"]),
        ("%", []),
        ("_", ["Ahmad Rizki", *EMPLOYEES[1:]]),
        ("a\x00hmad", ["Ahmad Rizki"]),
        ("budi", []),
        ("tidak ada", []),
    ],
)
def test_pencarian(admin, search, expected):
    assert found(admin, search=search) == expected


def test_garis_bawah_bukan_wildcard(admin):
    assert found(admin, search="aya_") == ["Maya Melinda"]
    assert found(admin, search="aya_m") == []


def test_saring_peran_dan_status(admin, seeded):
    seeded.execute(update(User).where(User.username == "maya_hr").values(is_active=False))
    assert found(admin, roleId=role_id(seeded)) == ["Ahmad Rizki"]
    assert found(admin, status="Nonaktif") == ["Maya Melinda"]
    assert "Maya Melinda" not in found(admin, status="Aktif")
    assert len(found(admin, status="Aktif")) == 5
    assert found(admin, roleId=role_id(seeded), status="Nonaktif") == []


def test_akun_terhapus_tidak_tampil(admin, seeded):
    seeded.execute(update(User).where(User.username == "maya_hr").values(deleted_at=func.now()))
    assert "Maya Melinda" not in found(admin)


def test_paginasi(admin):
    body = admin.get(URL, params={"limit": 2, "offset": 1}).json()
    assert [item["name"] for item in body["items"]] == EMPLOYEES[1:3]
    assert body["total"] == 6


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"roleId": 0},
        {"roleId": 2147483648},
        {"status": "Semua"},
        {"search": "x" * 101},
    ],
)
def test_parameter_daftar_tidak_valid(admin, params):
    assert admin.get(URL, params=params).status_code == 422
