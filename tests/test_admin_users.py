"""Pengelolaan akun karyawan."""

import pytest
from sqlalchemy import func, select, update

from app.core.security import verify_password
from app.models import AuditLog, Role, User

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


def new_user(db, **values):
    return {
        "name": "Rina Kusuma",
        "username": "rina_fin",
        "email": "rina.k@company.com",
        "roleId": role_id(db),
        "department": "Keuangan",
        "password": "Awal12345",
    } | values


def count_users(db):
    return db.scalar(select(func.count()).select_from(User))


def test_tambah_lalu_bisa_login(admin, seeded, login, audit):
    body = new_user(seeded, name=" Rina   Kusuma ", username=" rina_fin ")
    response = admin.post(URL, json=body)
    assert response.status_code == 201
    result = response.json()
    assert result["name"] == "Rina Kusuma"
    assert result["username"] == "rina_fin"
    assert result["role"] == "Finance"
    assert result["status"] == "Aktif"
    assert result["department"] == "Keuangan"
    user = get_user(seeded, "rina_fin")
    assert user.user_type == "KARYAWAN"
    assert verify_password("Awal12345", user.password_hash)
    assert audit("USER_CREATED").detail == "Akun rina_fin, peran Finance"
    session = login("rina_fin", "Awal12345")
    assert session.status_code == 200
    assert session.json()["user"]["roleType"] == "user"


def test_password_tidak_bocor(admin, seeded, caplog):
    response = admin.post(URL, json=new_user(seeded))
    admin.post(URL, json=new_user(seeded))
    invalid = admin.post(URL, json=new_user(seeded) | {"password": "Awal 12345"})
    details = " ".join(log.detail for log in seeded.scalars(select(AuditLog)))
    everything = response.text + invalid.text + details + caplog.text
    assert "Awal" not in everything
    assert "$2b$" not in everything
    assert "password" not in response.text


@pytest.mark.parametrize(
    "extra",
    [{"userType": "ADMINISTRATOR"}, {"user_type": "ADMINISTRATOR"}, {"isActive": False}],
)
def test_jenis_pengguna_tidak_bisa_dipilih(admin, seeded, extra):
    admin.post(URL, json=new_user(seeded) | extra)
    user = get_user(seeded, "rina_fin")
    assert user.user_type == "KARYAWAN"
    assert user.is_active


@pytest.mark.parametrize(
    ("values", "field"),
    [
        ({"username": "KARYAWAN_USER"}, "username"),
        ({"username": "super_admin"}, "username"),
        ({"email": "Ahmad.R@Company.com"}, "email"),
    ],
)
def test_tambah_ganda(admin, seeded, values, field):
    response = admin.post(URL, json=new_user(seeded, **values))
    assert response.status_code == 409
    assert response.json()["fields"] == [field]
    assert count_users(seeded) == 8


def test_username_akun_terhapus_tidak_bisa_dipakai_lagi(admin, seeded):
    seeded.execute(update(User).where(User.username == "maya_hr").values(deleted_at=func.now()))
    assert admin.post(URL, json=new_user(seeded, username="maya_hr")).status_code == 409


INVALID_FIELDS = [
    ({"name": ""}, "name"),
    ({"name": "x" * 151}, "name"),
    ({"email": "budi@gmail"}, "email"),
    ({"email": "a b@company.com"}, "email"),
    ({"email": "é@company.com"}, "email"),
    ({"email": "x" * 250 + "@a.co"}, "email"),
    ({"email": "a@company.com\nb@company.com"}, "email"),
    ({"department": "x" * 101}, "department"),
    ({"roleId": "1"}, "roleId"),
    ({"roleId": 0}, "roleId"),
    ({"roleId": 2147483648}, "roleId"),
    ({"roleId": 999999}, "roleId"),
    ({"roleId": None}, "roleId"),
]
INVALID_CREATE = [
    ({"username": "bud"}, "username"),
    ({"username": "a" * 16}, "username"),
    ({"username": "budi user 123!"}, "username"),
    ({"username": "büdi"}, "username"),
    ({"username": "budi\x00"}, "username"),
    ({"username": "١٢٣٤"}, "username"),
    ({"password": "hanyahurufaja"}, "password"),
    ({"password": "12345678"}, "password"),
    ({"password": "Abc1234"}, "password"),
    ({"password": ""}, "password"),
    ({"password": None}, "password"),
    ({"password": "A1" * 37}, "password"),
]


@pytest.mark.parametrize(("values", "field"), INVALID_FIELDS + INVALID_CREATE)
def test_tambah_tidak_valid(admin, seeded, values, field):
    response = admin.post(URL, json=new_user(seeded, **values))
    assert response.status_code == 422
    assert response.json()["fields"] == [field]
    assert count_users(seeded) == 8


@pytest.mark.parametrize("field", ["name", "username", "email", "roleId", "password"])
def test_tambah_wajib_lengkap(admin, seeded, field):
    body = new_user(seeded)
    del body[field]
    response = admin.post(URL, json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == [field]


@pytest.mark.parametrize("username", ["abcd", "a" * 15, "A_1b"])
def test_batas_username(admin, seeded, username):
    assert admin.post(URL, json=new_user(seeded, username=username)).status_code == 201


@pytest.mark.parametrize("department", [None, "", "  "])
def test_departemen_boleh_kosong(admin, seeded, department):
    body = admin.post(URL, json=new_user(seeded, department=department)).json()
    assert body["department"] is None
