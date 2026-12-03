"""Pemotongan teks berdasarkan jumlah token."""

from app.services.chunking import split_chunks


def words(text: str) -> int:
    return len(text.split())


def test_kalimat_digabung_sampai_batas_dengan_satu_kalimat_berulang():
    blocks = ["Satu dua tiga. Empat lima enam.", "Tujuh delapan sembilan. Sepuluh sebelas."]
    assert split_chunks(blocks, words, limit=6) == [
        "Satu dua tiga. Empat lima enam.",
        "Empat lima enam. Tujuh delapan sembilan.",
        "Tujuh delapan sembilan. Sepuluh sebelas.",
    ]


def test_setiap_potongan_dalam_batas():
    text = " ".join(f"Kalimat nomor {n} berisi kata tambahan." for n in range(50))
    chunks = split_chunks([text], words, limit=12)
    assert all(words(chunk) <= 12 for chunk in chunks)
    assert len(chunks) > 10


def test_kalimat_sangat_panjang_dipecah():
    text = " ".join(f"kata{n}" for n in range(25))
    chunks = split_chunks([text], words, limit=10)
    assert all(words(chunk) <= 10 for chunk in chunks)
    assert list(dict.fromkeys(" ".join(chunks).split())) == text.split()


def test_kalimat_terlalu_panjang_untuk_diulang():
    chunks = split_chunks(["a b c d e. f g h i j."], words, limit=5)
    assert chunks == ["a b c d e.", "f g h i j."]


def test_tanpa_teks():
    assert split_chunks([], words) == []
    assert split_chunks(["   "], words) == []


def test_tanda_tanya_dan_seru_memisahkan_kalimat():
    assert split_chunks(["Apa? Ya! Baik."], words, limit=1) == ["Apa?", "Ya!", "Baik."]
