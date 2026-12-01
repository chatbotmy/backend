"""UC-07 Kelola peran dan izin."""

import pytest
from sqlalchemy import func, select, update

from app.models import DocumentClassification, Role, User

URL = "/api/admin/roles"


def get_role(db, name="Finance"):
    return db.scalar(
        select(Role).where(Role.role_name == name).execution_options(populate_existing=True)
    )


def get_ids(db, *names):
    rows = db.scalars(select(DocumentClassification))
    by_name = {row.name: row.classification_id for row in rows}
    return [by_name[name] for name in names]


def count_roles(db):
    return db.scalar(select(func.count()).select_from(Role))


def names(role):
    return [item["name"] for item in role["permissions"]]


def test_daftar_peran(admin, seeded):
    roles = admin.get(URL).json()
    assert [role["name"] for role in roles] == [
        "CEO",
        "Finance",
        "HRD",
        "Legal Counsel",
        "IT Security",
        "Karyawan Umum",
    ]
    user = seeded.scalar(select(User).where(User.username == "karyawan_user"))
    assert roles[1] == {
        "roleId": user.role_id,
        "name": "Finance",
        "description": "Departemen keuangan dan anggaran",
        "permissions": [
            {"classificationId": get_ids(seeded, "Public")[0], "name": "Public", "level": "Low"},
            {"classificationId": get_ids(seeded, "Finance")[0], "name": "Finance", "level": "High"},
        ],
        "members": [
            {
                "userId": str(user.user_id),
                "name": "Ahmad Rizki",
                "email": "ahmad.r@company.com",
                "initial": "AR",
            }
        ],
    }


def test_anggota_terhapus_tidak_tampil_dan_urut_nama(admin, seeded):
    finance = get_role(seeded).role_id
    seeded.execute(
        update(User)
        .where(User.username.in_(["lia_umum", "bagus_legal", "eko_it"]))
        .values(role_id=finance)
    )
    seeded.execute(
        update(User).where(User.username == "eko_it").values(deleted_at=func.now(), is_active=False)
    )
    roles = admin.get(URL).json()
    members = [member["name"] for member in roles[1]["members"]]
    assert members == ["Ahmad Rizki", "Bagus Pratama", "Lia Anggraini"]


def test_tambah(admin, seeded, audit):
    finance, public = get_ids(seeded, "Finance", "Public")
    body = {
        "name": " Analis  Data ",
        "description": "Tim data",
        "classificationIds": [finance, public, finance],
    }
    response = admin.post(URL, json=body)
    assert response.status_code == 201
    role = response.json()
    assert role["name"] == "Analis Data"
    assert role["description"] == "Tim data"
    assert names(role) == ["Public", "Finance"]
    assert role["members"] == []
    assert role["roleId"] == get_role(seeded, "Analis Data").role_id
    assert audit("ROLE_CREATED").detail == "Peran Analis Data, izin: Finance, Public"


def test_tambah_tanpa_izin_tidak_diam_diam_memberi_public(admin):
    role = admin.post(URL, json={"name": "Kosong", "classificationIds": []}).json()
    assert role["permissions"] == []


def test_nama_ganda_saat_tambah(admin, seeded):
    response = admin.post(URL, json={"name": "finance", "classificationIds": []})
    assert response.status_code == 409
    assert response.json()["fields"] == ["name"]
    assert count_roles(seeded) == 6


INVALID_ROLES = [
    ({"classificationIds": []}, "name"),
    ({"name": " ", "classificationIds": []}, "name"),
    ({"name": "x" * 101, "classificationIds": []}, "name"),
    ({"name": "A"}, "classificationIds"),
    ({"name": "A", "classificationIds": None}, "classificationIds"),
    ({"name": "A", "classificationIds": [0]}, "classificationIds"),
    ({"name": "A", "classificationIds": ["1"]}, "classificationIds"),
    ({"name": "A", "classificationIds": [True]}, "classificationIds"),
    ({"name": "A", "classificationIds": [2147483648]}, "classificationIds"),
    ({"name": "A", "classificationIds": [999999]}, "classificationIds"),
    ({"name": "A", "classificationIds": [1] * 101}, "classificationIds"),
    ({"name": "A", "classificationIds": [], "description": "x" * 501}, "description"),
]


@pytest.mark.parametrize(("body", "field"), INVALID_ROLES)
def test_tambah_tidak_valid(admin, seeded, body, field):
    response = admin.post(URL, json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == [field]
    assert count_roles(seeded) == 6


@pytest.mark.parametrize("make", [lambda value: [str(value)], lambda value: [value] * 101])
def test_izin_yang_ada_tetap_diperiksa_bentuknya(admin, seeded, make):
    body = {"name": "A", "classificationIds": make(get_ids(seeded, "Public")[0])}
    response = admin.post(URL, json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == ["classificationIds"]


def test_satu_izin_tidak_dikenal_membatalkan_semuanya(admin, seeded):
    body = {"name": "A", "classificationIds": [*get_ids(seeded, "Public"), 999999]}
    assert admin.post(URL, json=body).status_code == 422
    assert get_role(seeded, "A") is None
