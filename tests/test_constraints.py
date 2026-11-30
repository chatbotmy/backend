"""Aturan data yang harus ditegakkan oleh database."""

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    AuditStatus,
    ChatHistory,
    ChatMessage,
    Document,
    DocumentChunk,
    DocumentClassification,
    MessageSource,
    Role,
    User,
    UserType,
    document_classification_map,
)


def get_role(db: Session, name: str = "Finance") -> Role:
    return db.scalars(select(Role).where(Role.role_name == name)).one()


def get_user(db: Session, username: str = "karyawan_user") -> User:
    return db.scalars(select(User).where(User.username == username)).one()


def new_user(**values: object) -> User:
    defaults = {
        "username": "baru",
        "password_hash": "x",
        "full_name": "Baru",
        "email": "baru@company.com",
    }
    return User(**(defaults | values))


def new_document(db: Session, *classification_names: str) -> Document:
    document = Document(
        file_name="panduan.pdf",
        file_type="PDF",
        file_size_bytes=1,
        storage_path="x",
        classifications=list(
            db.scalars(
                select(DocumentClassification).where(
                    DocumentClassification.name.in_(classification_names)
                )
            )
        ),
    )
    db.add(document)
    db.flush()
    return document


@pytest.mark.parametrize("user_type", [UserType.ADMINISTRATOR, UserType.AUDITOR])
def test_admin_dan_auditor_tidak_boleh_punya_role(seeded: Session, user_type: UserType) -> None:
    seeded.add(new_user(user_type=user_type, role=get_role(seeded)))
    with pytest.raises(IntegrityError, match="chk_users_role"):
        seeded.flush()


def test_karyawan_wajib_punya_role(seeded: Session) -> None:
    seeded.add(new_user(user_type=UserType.KARYAWAN))
    with pytest.raises(IntegrityError, match="chk_users_role"):
        seeded.flush()


@pytest.mark.parametrize(
    ("values", "constraint"),
    [
        ({"username": "KARYAWAN_USER"}, "users_username_key"),
        ({"email": "Ahmad.R@Company.com"}, "users_email_key"),
    ],
)
def test_username_dan_email_unik_tanpa_beda_huruf_besar(
    seeded: Session, values: dict[str, str], constraint: str
) -> None:
    seeded.add(new_user(role=get_role(seeded), **values))
    with pytest.raises(IntegrityError, match=constraint):
        seeded.flush()


def test_role_terpakai_tidak_bisa_dihapus(seeded: Session) -> None:
    seeded.delete(get_role(seeded))
    with pytest.raises(IntegrityError, match="users_role_id_fkey"):
        seeded.flush()


def test_klasifikasi_terpakai_tidak_bisa_dihapus(seeded: Session) -> None:
    new_document(seeded, "Confidential")
    with pytest.raises(IntegrityError, match="document_classification_map"):
        seeded.execute(
            delete(DocumentClassification).where(DocumentClassification.name == "Confidential")
        )


def test_ukuran_dokumen_tidak_boleh_negatif(seeded: Session) -> None:
    seeded.add(Document(file_name="x", file_type="PDF", file_size_bytes=-1, storage_path="x"))
    with pytest.raises(IntegrityError, match="chk_documents_size"):
        seeded.flush()


def test_sitasi_bertahan_setelah_dokumen_dihapus(seeded: Session) -> None:
    document = new_document(seeded, "Public", "HR")
    chunk = DocumentChunk(document=document, chunk_index=0, chunk_text="isi", embedding=[0.1] * 768)
    seeded.add(chunk)
    seeded.flush()
    source = MessageSource(chunk_id=chunk.chunk_id, document_name=document.file_name)
    message = ChatMessage(question_text="q", sources=[source])
    seeded.add(ChatHistory(user_id=get_user(seeded).user_id, messages=[message]))
    seeded.flush()

    seeded.delete(document)
    seeded.flush()
    seeded.refresh(source)

    assert source.chunk_id is None
    assert source.document_name == "panduan.pdf"
    remaining = select(func.count()).select_from(document_classification_map)
    assert seeded.scalar(remaining) == 0


def test_audit_log_bertahan_saat_user_dihapus(seeded: Session) -> None:
    user = get_user(seeded)
    log = AuditLog(
        user_id=user.user_id,
        username_snapshot=user.username,
        action="LOGIN_ATTEMPT",
        documents=["panduan.pdf"],
        status=AuditStatus.BERHASIL,
    )
    seeded.add(log)
    seeded.flush()

    seeded.execute(delete(User).where(User.user_id == user.user_id))
    seeded.refresh(log)

    assert log.user_id is None
    assert log.username_snapshot == "karyawan_user"
    assert log.documents == ["panduan.pdf"]
