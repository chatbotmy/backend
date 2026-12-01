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
| `app/services` | Logika autentikasi, audit, dan hak akses |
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
