"""Unit test White-Box (Basis Path Testing - Pola Tangga) untuk AuditFilter.conditions() — V(G) = 9 (8 Feasible Paths)."""

import uuid
from datetime import datetime, timezone

from app.models.system import AuditStatus
from app.services.audit_log_service import AuditFilter
from app.services.audit_service import AuditAction

UID = uuid.UUID("11111111-1111-1111-1111-111111111111")
START = datetime(2026, 12, 1, tzinfo=timezone.utc)
END = datetime(2026, 12, 23, tzinfo=timezone.utc)


def test_p1_semua_false_tanpa_filter():
    f = AuditFilter()
    assert f.conditions(with_status=False) == []


def test_p2_tambah_search_d1_d2_true():
    f = AuditFilter(search="LOGIN")
    conds = f.conditions(with_status=False)
    assert len(conds) == 1
    assert "OR" in str(conds[0]).upper()


def test_p3_tambah_user_id_d3_true():
    f = AuditFilter(search="LOGIN", user_id=UID)
    conds = f.conditions(with_status=False)
    assert len(conds) == 2


def test_p4_tambah_action_d4_true():
    f = AuditFilter(search="LOGIN", user_id=UID, action=AuditAction.LOGIN_ATTEMPT)
    conds = f.conditions(with_status=False)
    assert len(conds) == 3


def test_p5_tambah_start_d5_true():
    f = AuditFilter(search="LOGIN", user_id=UID, action=AuditAction.LOGIN_ATTEMPT, start=START)
    conds = f.conditions(with_status=False)
    assert len(conds) == 4


def test_p6_tambah_end_d6_true():
    f = AuditFilter(search="LOGIN", user_id=UID, action=AuditAction.LOGIN_ATTEMPT, start=START, end=END)
    conds = f.conditions(with_status=False)
    assert len(conds) == 5


def test_p7_aktifkan_with_status_d7_true_d8_false():
    f = AuditFilter(search="LOGIN", user_id=UID, action=AuditAction.LOGIN_ATTEMPT, start=START, end=END)
    conds = f.conditions(with_status=True)
    assert len(conds) == 5


def test_p8_tambah_status_semua_true():
    f = AuditFilter(
        search="LOGIN",
        user_id=UID,
        action=AuditAction.LOGIN_ATTEMPT,
        start=START,
        end=END,
        status=AuditStatus.BERHASIL,
    )
    conds = f.conditions(with_status=True)
    assert len(conds) == 6
