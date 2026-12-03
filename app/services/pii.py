"""Penyamaran data pribadi sebelum teks dikirim ke LLM (NFR-SEC-005)."""

import re

PATTERNS = [
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[EMAIL]"),
    (re.compile(r"(?<!\d)\d{16}(?!\d)"), "[NIK]"),
    (re.compile(r"(?<![\w+])(?:\+62|62|0)\s?8[\d\s-]{7,13}\d(?!\d)"), "[TELEPON]"),
]


def mask(text: str) -> str:
    for pattern, replacement in PATTERNS:
        text = pattern.sub(replacement, text)
    return text
