"""Pemotongan teks. Potongan kecil membuat embedding tetap tajam."""

import re
from collections.abc import Callable, Iterable

CHUNK_TOKENS = 80
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")

CountTokens = Callable[[str], int]


def _fit(sentence: str, count: CountTokens, limit: int) -> list[str]:
    """Kalimat yang terlalu panjang dipecah per kelompok kata."""
    if count(sentence) <= limit:
        return [sentence]
    words, size = sentence.split(), max(1, limit // 2)
    pieces = []
    while words:
        piece, words = words[:size], words[size:]
        while len(piece) > 1 and count(" ".join(piece)) > limit:
            words = piece[len(piece) // 2 :] + words
            piece = piece[: len(piece) // 2]
        pieces.append(" ".join(piece))
    return pieces


def split_chunks(blocks: Iterable[str], count: CountTokens, limit: int = CHUNK_TOKENS) -> list[str]:
    """Kalimat digabung sampai batas token. Satu kalimat terakhir diulang di potongan berikutnya."""
    sentences = [
        piece
        for block in blocks
        for sentence in SENTENCE_END.split(block)
        if sentence.strip()
        for piece in _fit(sentence.strip(), count, limit)
    ]
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for sentence in sentences:
        tokens = count(sentence)
        if current and size + tokens > limit:
            chunks.append(" ".join(current))
            overlap = current[-1]
            overlap_tokens = count(overlap)
            if overlap_tokens + tokens <= limit:
                current, size = [overlap], overlap_tokens
            else:
                current, size = [], 0
        current.append(sentence)
        size += tokens
    if current:
        chunks.append(" ".join(current))
    return chunks
