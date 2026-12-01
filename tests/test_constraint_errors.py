"""Pelanggaran constraint yang tidak dikenal tidak boleh disamarkan."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import ConflictError
from app.models import Role
from app.services import constraints


def test_constraint_dikenal_dan_transaksi_tetap_hidup(seeded):
    errors = {"roles_role_name_key": ConflictError("bentrok", "name")}
    with pytest.raises(ConflictError), constraints.translate(seeded, errors):
        seeded.add(Role(role_name="ceo"))
    assert seeded.scalar(select(func.count()).select_from(Role)) == 6


def test_constraint_tidak_dikenal_diteruskan(seeded):
    with pytest.raises(IntegrityError), constraints.translate(seeded, {}):
        seeded.add(Role(role_name="ceo"))
