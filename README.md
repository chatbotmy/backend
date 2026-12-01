# SCCA Backend

Backend API Sistem Chatbot Cerdas & Aman (SCCA), tugas besar Implementasi dan Pengujian Perangkat Lunak, Kelompok 1.

## Teknologi

- Python 3.13, FastAPI, SQLAlchemy, Alembic
- PostgreSQL 17 dengan pgvector
- pytest dan ruff

## Menjalankan

Prasyarat: Python 3.13 dan Docker Desktop yang sedang berjalan.

```bash
cp .env.example .env          # lalu isi POSTGRES_PASSWORD, SEED_PASSWORD, dan JWT_SECRET
docker compose up -d --wait

python3.13 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'

alembic upgrade head
python -m app.seed
python -m app
```

Dokumentasi API: http://127.0.0.1:8001/docs

## Pengujian

```bash
pytest
ruff check . && ruff format --check .
```

Test memakai database `chatbot_test`, yang dibuat otomatis saat container pertama kali dijalankan. Seluruh tabel di database itu dihapus dan dibuat ulang setiap kali test berjalan.

## Struktur

| Folder | Isi |
|---|---|
| `app/core` | Konfigurasi, koneksi database, keamanan |
| `app/controllers` | Endpoint API (Control pada DPPL) |
| `app/models` | Entity database |
| `app/schemas` | Bentuk request dan response |
| `app/services` | Logika autentikasi, percakapan, audit, dan hak akses |
| `app/seed.py` | Data awal dan akun demo |
| `migrations` | Migrasi Alembic |
| `tests` | Pengujian otomatis |
| `docs/schema` | Skema SQL untuk dokumentasi |

Perubahan skema dilakukan lewat migrasi Alembic. File di `docs/schema` hanya salinan untuk dibaca.

## Autentikasi

| Endpoint | Fungsi |
|---|---|
| `POST /api/login` | Verifikasi kredensial, membuat sesi, mengirim JWT lewat cookie HttpOnly |
| `POST /api/logout` | Mencabut sesi di server dan menghapus cookie |
| `GET /api/me` | Data pengguna yang sedang login |

- Frontend memanggil API lewat proxy dengan origin yang sama, sehingga token tidak perlu disimpan di JavaScript.
- Permintaan mutasi dari origin di luar `APP_ORIGINS` ditolak dengan 403.
- Login dibatasi 5 kegagalan per username dan IP, serta 30 kegagalan per IP, dalam 15 menit.
- Jalankan server dengan `python -m app`. Perintah ini mengabaikan header `X-Forwarded-For`, sehingga IP pada audit dan batas login tidak bisa dipalsukan.
- Respons galat selalu berbentuk `{"message": "..."}`.

Keterbatasan yang diketahui:

- Di belakang proxy Vite, semua klien tercatat dengan IP proxy. Batas 30 kegagalan per IP menjadi berlaku untuk semua pengguna bersama.
- `audit_logs` dilindungi trigger dari UPDATE, DELETE, dan TRUNCATE. Akun database `scca` masih pemilik tabel, sehingga secara teknis dapat mematikan trigger. Akun dengan hak terbatas dan masa simpan log belum dibuat.

## Percakapan

Seluruh endpoint hanya untuk karyawan. Administrator dan auditor mendapat 403, dan penolakannya tercatat di audit.

| Endpoint | Fungsi |
|---|---|
| `POST /api/chat` | Mengirim `question`. Tanpa `historyId`, percakapan baru dibuat |
| `GET /api/chat/history` | Daftar percakapan, yang terbaru di atas (`limit`, `offset`) |
| `GET /api/chat/history/{id}` | Isi satu percakapan beserta sitasi |
| `DELETE /api/chat/history/{id}` | Menghapus percakapan |
| `PUT /api/chat/messages/{id}/feedback` | Umpan balik `rating`: `up`, `down`, atau `null` untuk membatalkan |

- Jawaban masih sementara dan tanpa sitasi, karena pencarian dokumen dan LLM belum terhubung. Di `APP_ENV=production`, jawaban sementara tidak dipakai dan API mengembalikan 503.
- Percakapan milik orang lain menghasilkan 404, sama seperti percakapan yang tidak ada.
- Pertanyaan disimpan sebelum dijawab. Jika penyusunan jawaban gagal, API mengembalikan 503 beserta `historyId` dan `messageId`, dan `answer` pada riwayat bernilai `null`.
- Teks setiap pertanyaan dicatat di audit (NFR-SEC-007). Catatan itu tetap ada setelah percakapan dihapus.
- Pertanyaan maksimal 2000 karakter. Karakter kontrol dan karakter tak terlihat dibuang.

Keterbatasan yang diketahui:

- Belum ada batas jumlah pertanyaan per pengguna.
- Server memproses paling banyak 40 permintaan sekaligus. Permintaan lain menunggu jika semuanya sedang menyusun jawaban.

## Akun demo

Dibuat oleh `python -m app.seed` dengan password dari `SEED_PASSWORD`. Seed menolak berjalan jika `APP_ENV=production`.

| Username | Jenis | Peran |
|---|---|---|
| `super_admin` | Administrator | - |
| `auditor_int` | Auditor | - |
| `alex_ceo` | Karyawan | CEO |
| `karyawan_user` | Karyawan | Finance |
| `maya_hr` | Karyawan | HRD |
| `bagus_legal` | Karyawan | Legal Counsel |
| `eko_it` | Karyawan | IT Security |
| `lia_umum` | Karyawan | Karyawan Umum |
