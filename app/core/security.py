"""Hash password dan aturan kekuatan password."""

import re

import bcrypt

# Sama dengan PASSWORD_REGEX pada frontend (tugas Week 9).
PASSWORD_REGEX = re.compile(r"(?=.*[A-Za-z])(?=.*[0-9])[A-Za-z0-9@$!%*#?&]{8,}")
# bcrypt hanya memproses 72 byte pertama dari password.
MAX_PASSWORD_BYTES = 72
BCRYPT_ROUNDS = 12


def is_valid_password(password: str) -> bool:
    return (
        PASSWORD_REGEX.fullmatch(password) is not None
        and len(password.encode()) <= MAX_PASSWORD_BYTES
    )


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(BCRYPT_ROUNDS)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    raw = password.encode()
    if len(raw) > MAX_PASSWORD_BYTES:
        return False
    return bcrypt.checkpw(raw, password_hash.encode())


# Dipakai saat username tidak ditemukan agar lama respons tetap serupa.
DUMMY_PASSWORD_HASH = hash_password("tidak-dipakai")
