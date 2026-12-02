"""UC-07 Kelola peran dan izin."""

import pytest
from sqlalchemy import func, select, update

from app.models import Document, DocumentClassification, Role, User
from app.services.access_policy import accessible_document_ids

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


def readable(db, username):
    user_id = db.scalar(select(User.user_id).where(User.username == username))
    ids = accessible_document_ids(user_id)
    return set(db.scalars(select(Document.file_name).where(Document.document_id.in_(ids))))


def add_document(db, name, *classifications):
    ids = get_ids(db, *classifications)
    rows = db.scalars(
        select(DocumentClassification).where(DocumentClassification.classification_id.in_(ids))
    )
    db.add(
        Document(
            file_name=name,
            file_type="PDF",
            file_size_bytes=1,
            storage_path="x",
            classifications=list(rows),
        )
    )
    db.flush()


def test_ubah_langsung_mengubah_akses_anggota(admin, seeded, audit):
    for name in ("Finance", "HR", "Public"):
        add_document(seeded, name, name)
    assert readable(seeded, "karyawan_user") == {"Finance", "Public"}
    role = get_role(seeded)
    before = role.updated_at
    body = {
        "name": "Keuangan",
        "description": None,
        "classificationIds": get_ids(seeded, "HR", "Public"),
    }
    response = admin.put(f"{URL}/{role.role_id}", json=body)
    assert response.status_code == 200
    assert response.json()["name"] == "Keuangan"
    assert response.json()["description"] is None
    assert names(response.json()) == ["Public", "HR"]
    assert [member["name"] for member in response.json()["members"]] == ["Ahmad Rizki"]
    assert readable(seeded, "karyawan_user") == {"HR", "Public"}
    assert readable(seeded, "maya_hr") == {"HR", "Public"}
    assert readable(seeded, "lia_umum") == {"Public"}
    assert get_role(seeded, "Keuangan").updated_at > before
    assert audit("ROLE_UPDATED").detail == (
        "Peran Finance menjadi Keuangan, izin: [Finance, Public] menjadi [HR, Public]"
    )


def test_ubah_izin_saja_memperbarui_waktu(admin, seeded):
    role = get_role(seeded)
    before = role.updated_at
    body = {"name": "Finance", "description": role.description, "classificationIds": []}
    assert admin.put(f"{URL}/{role.role_id}", json=body).status_code == 200
    assert get_role(seeded).updated_at > before


def test_ubah_nama_ganda(admin, seeded):
    role_id = get_role(seeded).role_id
    response = admin.put(f"{URL}/{role_id}", json={"name": "ceo", "classificationIds": []})
    assert response.status_code == 409
    assert response.json()["fields"] == ["name"]
    assert sorted(row.name for row in get_role(seeded).permissions) == ["Finance", "Public"]


def test_ubah_huruf_besar_nama_sendiri(admin, seeded):
    role_id = get_role(seeded).role_id
    response = admin.put(f"{URL}/{role_id}", json={"name": "FINANCE", "classificationIds": []})
    assert response.json()["name"] == "FINANCE"


@pytest.mark.parametrize(("body", "field"), INVALID_ROLES)
def test_ubah_tidak_valid(admin, seeded, body, field):
    response = admin.put(f"{URL}/{get_role(seeded).role_id}", json=body)
    assert response.status_code == 422
    assert response.json()["fields"] == [field]
    assert sorted(row.name for row in get_role(seeded).permissions) == ["Finance", "Public"]


def test_ubah_yang_tidak_ada(admin):
    body = {"name": "A", "classificationIds": []}
    assert admin.put(f"{URL}/999999", json=body).status_code == 404
    assert admin.put(f"{URL}/2147483648", json=body).status_code == 422


def test_hapus_peran_tanpa_anggota(admin, seeded, audit):
    body = {"name": "Sementara", "classificationIds": get_ids(seeded, "Public")}
    role_id = admin.post(URL, json=body).json()["roleId"]
    assert admin.delete(f"{URL}/{role_id}").status_code == 204
    assert get_role(seeded, "Sementara") is None
    assert count_roles(seeded) == 6
    assert audit("ROLE_DELETED").detail == "Peran Sementara, izin: Public"


def test_hapus_peran_yang_dipakai(admin, seeded):
    finance = get_role(seeded).role_id
    seeded.execute(
        update(User)
        .where(User.username.in_(["lia_umum", "eko_it"]))
        .values(role_id=finance, deleted_at=func.now(), is_active=False)
    )
    response = admin.delete(f"{URL}/{finance}")
    assert response.status_code == 409
    assert response.json()["message"] == (
        "Peran masih dipakai 1 akun, dan 2 akun yang sudah dihapus."
    )
    assert get_role(seeded) is not None


def test_hapus_peran_yang_hanya_dipakai_akun_terhapus(admin, seeded):
    seeded.execute(
        update(User)
        .where(User.username == "karyawan_user")
        .values(deleted_at=func.now(), is_active=False)
    )
    response = admin.delete(f"{URL}/{get_role(seeded).role_id}")
    assert response.status_code == 409


def test_hapus_peran_yang_tidak_ada(admin):
    assert admin.delete(f"{URL}/999999").status_code == 404
    assert admin.delete(f"{URL}/0").status_code == 422
