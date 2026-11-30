# SCCA Backend

Backend API Sistem Chatbot Cerdas & Aman (SCCA), tugas besar Implementasi dan Pengujian Perangkat Lunak, Kelompok 1.

## Teknologi

- Python 3.13, FastAPI, SQLAlchemy, Alembic
- PostgreSQL 17 dengan pgvector
- pytest dan ruff

## Menjalankan

Prasyarat: Python 3.13 dan Docker Desktop yang sedang berjalan.

```bash
cp .env.example .env          # lalu isi POSTGRES_PASSWORD dan SEED_PASSWORD
docker compose up -d --wait

python3.13 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'

alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload --port 8001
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
| `app/seed.py` | Data awal dan akun demo |
| `migrations` | Migrasi Alembic |
| `tests` | Pengujian otomatis |
| `docs/schema` | Skema SQL untuk dokumentasi |

Perubahan skema dilakukan lewat migrasi Alembic. File di `docs/schema` hanya salinan untuk dibaca.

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
