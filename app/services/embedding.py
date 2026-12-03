"""Model embedding lokal (fastembed). Isi dokumen tidak dikirim ke layanan luar untuk embedding."""

import threading
from collections.abc import Sequence
from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings


class Embedder(Protocol):
    model_name: str

    def count_tokens(self, text: str) -> int: ...

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class FastEmbedder:
    def __init__(self, model_name: str, cache_dir: str) -> None:
        self.model_name = model_name
        self._cache_dir = cache_dir
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                from fastembed import TextEmbedding

                self._model = TextEmbedding(self.model_name, cache_dir=self._cache_dir)
        return self._model

    def count_tokens(self, text: str) -> int:
        return len(self._load().model.tokenizer.encode(text, add_special_tokens=False).ids)

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._load().embed(list(texts), batch_size=32)]


@lru_cache
def get_embedder() -> Embedder:
    settings = get_settings()
    return FastEmbedder(settings.embedding_model, str(settings.embedding_cache_dir))


if __name__ == "__main__":
    embedder = get_embedder()
    embedder.embed(["unduh model"])
    print(f"Model {embedder.model_name} siap.")
