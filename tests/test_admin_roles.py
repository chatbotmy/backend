"""UC-07 Kelola peran dan izin."""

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
