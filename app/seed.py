"""Data awal. Aman dijalankan berulang: baris yang sudah ada tidak diubah."""

import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_engine
from app.core.security import hash_password, is_valid_password
from app.models import ClassificationLevel, DocumentClassification, Role, User, UserType

CLASSIFICATIONS = [
    ("Public", "Dokumen yang dapat diakses semua karyawan", ClassificationLevel.LOW),
    ("HR", "Dokumen terkait sumber daya manusia", ClassificationLevel.MEDIUM),
    ("Finance", "Dokumen keuangan dan laporan anggaran", ClassificationLevel.HIGH),
    ("Legal", "Dokumen legal, perizinan, dan hukum", ClassificationLevel.HIGH),
    ("IT", "Dokumen infrastruktur teknis dan keamanan sistem", ClassificationLevel.MEDIUM),
    ("Sales", "Dokumen penawaran klien dan strategi penjualan", ClassificationLevel.MEDIUM),
    ("Confidential", "Dokumen rahasia tingkat tinggi", ClassificationLevel.CRITICAL),
]

ROLES = [
    (
        "CEO",
        "Akses baca seluruh dokumen perusahaan",
        ["Public", "HR", "Finance", "Legal", "IT", "Sales", "Confidential"],
    ),
    ("Finance", "Departemen keuangan dan anggaran", ["Public", "Finance"]),
    ("HRD", "Departemen sumber daya manusia", ["Public", "HR"]),
    ("Legal Counsel", "Departemen hukum dan kontrak", ["Public", "Legal"]),
    ("IT Security", "Infrastruktur server dan keamanan siber", ["Public", "IT"]),
    ("Karyawan Umum", "Dokumen umum yang tidak sensitif", ["Public"]),
]

USERS = [
    ("super_admin", "Budi Santoso", "budi.s", "IT", UserType.ADMINISTRATOR, None),
    ("auditor_int", "Siti Nurhalizah", "siti.n", "Kepatuhan", UserType.AUDITOR, None),
    ("alex_ceo", "Alexander Hartanto", "alex", "Executive Board", UserType.KARYAWAN, "CEO"),
    ("karyawan_user", "Ahmad Rizki", "ahmad.r", "Finance", UserType.KARYAWAN, "Finance"),
    ("maya_hr", "Maya Melinda", "maya.m", "Human Resources", UserType.KARYAWAN, "HRD"),
    ("bagus_legal", "Bagus Pratama", "bagus.p", "Legal", UserType.KARYAWAN, "Legal Counsel"),
    ("eko_it", "Eko Prasetyo", "eko.p", "IT", UserType.KARYAWAN, "IT Security"),
    ("lia_umum", "Lia Anggraini", "lia.a", "Operasional", UserType.KARYAWAN, "Karyawan Umum"),
]


def seed(session: Session, password: str) -> None:
    if not is_valid_password(password):
        raise ValueError("SEED_PASSWORD minimal 8 karakter dengan kombinasi huruf dan angka.")

    classifications = {c.name: c for c in session.scalars(select(DocumentClassification))}
    for name, description, level in CLASSIFICATIONS:
        if name not in classifications:
            row = DocumentClassification(name=name, description=description, level=level)
            session.add(row)
            classifications[name] = row

    roles = {r.role_name: r for r in session.scalars(select(Role))}
    for name, description, permissions in ROLES:
        if name not in roles:
            row = Role(
                role_name=name,
                description=description,
                permissions=[classifications[p] for p in permissions],
            )
            session.add(row)
            roles[name] = row

    usernames = set(session.scalars(select(User.username)))
    for username, full_name, email, department, user_type, role_name in USERS:
        if username not in usernames:
            session.add(
                User(
                    username=username,
                    password_hash=hash_password(password),
                    full_name=full_name,
                    email=f"{email}@company.com",
                    department=department,
                    user_type=user_type,
                    role=roles[role_name] if role_name else None,
                )
            )
    session.flush()


MIN_PRODUCTION_SEED_LENGTH = 16


def check_allowed(settings: Settings, argv: list[str]) -> None:
    """Akun demo di server publik hanya dengan persetujuan eksplisit dan password panjang."""
    if settings.seed_password is None:
        sys.exit("SEED_PASSWORD belum diisi pada .env.")
    if not settings.is_production:
        return
    if "--allow-production" not in argv:
        sys.exit("Seed akun demo di production harus memakai --allow-production.")
    if len(settings.seed_password.get_secret_value()) < MIN_PRODUCTION_SEED_LENGTH:
        sys.exit(f"SEED_PASSWORD di production minimal {MIN_PRODUCTION_SEED_LENGTH} karakter.")


def main() -> None:
    settings = get_settings()
    check_allowed(settings, sys.argv[1:])
    try:
        with Session(get_engine()) as session, session.begin():
            seed(session, settings.seed_password.get_secret_value())
    except ValueError as error:
        sys.exit(str(error))
    print("Seed selesai.")


if __name__ == "__main__":
    main()
