# SCCA Backend

Backend API Sistem Chatbot Cerdas & Aman (SCCA), tugas besar Implementasi dan Pengujian Perangkat Lunak, Kelompok 1.

## Teknologi

- Python 3.13, FastAPI, SQLAlchemy, Alembic
- PostgreSQL 17 dengan pgvector
- fastembed untuk embedding, LLM lewat OpenRouter
- pytest dan ruff

## Menjalankan

Prasyarat: Python 3.13 dan Docker Desktop yang sedang berjalan.

```bash
cp .env.example .env          # lalu isi POSTGRES_PASSWORD, APP_DB_PASSWORD, SEED_PASSWORD, JWT_SECRET, dan LLM_API_KEY
docker compose up -d --wait

python3.13 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
python -m app.services.embedding   # mengunduh model embedding sekitar 1 GB, cukup sekali

alembic upgrade head
python -m app.db_roles             # membuat role login APP_DB_USER untuk aplikasi
python -m app.seed
python -m app
```

Jika backend berada di belakang reverse proxy, isi `TRUSTED_PROXIES` dengan alamat proxy itu, misalnya `["172.18.0.0/16"]`. Hanya dari alamat tersebut header `X-Forwarded-For` dibaca, sehingga IP klien di audit dan pembatas login adalah IP asli.

Migrasi, `app.db_roles`, dan retensi audit memakai `POSTGRES_USER` sebagai pemilik database. Aplikasi sendiri memakai `APP_DB_USER`, yang tidak dapat mengubah struktur tabel atau log audit. Jika `APP_DB_USER` dikosongkan, aplikasi memakai pemilik database. Mode production menolak keadaan itu.

Dokumentasi API: http://127.0.0.1:8001/docs

Panduan menghubungkan frontend Vue ada di [docs/integrasi-frontend.md](docs/integrasi-frontend.md).

## Deploy

Deploy ke VPS memakai `compose.prod.yaml` dengan Caddy untuk HTTPS. Langkahnya ada di [docs/deploy.md](docs/deploy.md).

## Pengujian

```bash
pytest
ruff check . && ruff format --check .
```

Test memakai database `chatbot_test`, yang dibuat otomatis saat container pertama kali dijalankan. Seluruh tabel di database itu dihapus dan dibuat ulang setiap kali test berjalan.

Test berjalan sebagai role `scca_app_test` dengan hak yang sama seperti aplikasi. Role itu dibuat otomatis, sehingga `POSTGRES_USER` perlu hak CREATEROLE dan CREATEDB.

## Struktur

| Folder | Isi |
|---|---|
| `app/core` | Konfigurasi, koneksi database, keamanan |
| `app/controllers` | Endpoint API (Control pada DPPL) |
| `app/models` | Entity database |
| `app/schemas` | Bentuk request dan response |
| `app/services` | Logika autentikasi, percakapan, administrasi, audit, dan hak akses |
| `app/seed.py` | Data awal dan akun demo |
| `app/db_roles.py` | Pembuatan role login aplikasi |
| `app/audit_retention.py` | Penghapusan log audit yang melewati masa retensi |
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

- Jawaban disusun dari dokumen yang boleh dibaca pengguna. Penjelasan lengkap ada di bagian Jawaban dan pengindeksan.
- Percakapan milik orang lain menghasilkan 404, sama seperti percakapan yang tidak ada.
- Pertanyaan disimpan sebelum dijawab. Jika penyusunan jawaban gagal, API mengembalikan 503 beserta `historyId` dan `messageId`, dan `answer` pada riwayat bernilai `null`.
- Teks setiap pertanyaan dicatat di audit (NFR-SEC-007). Catatan itu tetap ada setelah percakapan dihapus.
- Pertanyaan maksimal 2000 karakter. Karakter kontrol dan karakter tak terlihat dibuang.

Keterbatasan yang diketahui:

- Server memproses paling banyak 40 permintaan sekaligus. Permintaan lain menunggu jika semuanya sedang menyusun jawaban.

## Administrasi

Seluruh endpoint hanya untuk administrator. Karyawan dan auditor mendapat 403, dan penolakannya tercatat di audit. Setiap perubahan juga tercatat di audit.

| Endpoint | Fungsi |
|---|---|
| `GET /api/admin/classifications` | Daftar klasifikasi beserta jumlah dokumen |
| `POST /api/admin/classifications` | Menambah klasifikasi |
| `DELETE /api/admin/classifications/{id}` | Menghapus klasifikasi yang tidak dipakai dokumen |
| `GET /api/admin/roles` | Daftar peran, izin, dan anggota |
| `POST /api/admin/roles` | Menambah peran |
| `PUT /api/admin/roles/{id}` | Mengubah peran dan izinnya |
| `DELETE /api/admin/roles/{id}` | Menghapus peran yang tidak dipakai akun |
| `GET /api/admin/users` | Daftar karyawan (`search`, `roleId`, `status`, `limit`, `offset`) |
| `POST /api/admin/users` | Menambah karyawan |
| `PUT /api/admin/users/{id}` | Mengubah data, peran, dan status karyawan |
| `DELETE /api/admin/users/{id}` | Menghapus karyawan |
| `GET /api/admin/documents` | Daftar dokumen (`search`, `classificationId`, `limit`, `offset`) |
| `POST /api/admin/documents` | Mengunggah dokumen (`multipart/form-data`) |
| `GET /api/admin/documents/{id}/file` | Mengunduh berkas untuk pratinjau |
| `PUT /api/admin/documents/{id}` | Mengubah klasifikasi dokumen |
| `DELETE /api/admin/documents/{id}` | Menghapus dokumen beserta berkasnya |
| `POST /api/admin/documents/index` | Mengindeks dokumen baru atau yang gagal sebelumnya |
| `GET /api/admin/index-jobs` | Riwayat dan status proses indeks |

- Izin akses pada peran adalah klasifikasi dokumen, sehingga tidak ada endpoint izin terpisah.
- Perubahan izin, peran, dan klasifikasi langsung berlaku, termasuk pada sesi yang sedang berjalan.
- Akun administrator dan auditor tidak dapat dilihat, ditambah, diubah, atau dihapus lewat API.
- Menonaktifkan atau menghapus karyawan langsung mencabut semua sesinya. Akun terhapus disembunyikan, sedangkan riwayat percakapan dan jejak auditnya tetap ada. Username dan email akun terhapus tidak dapat dipakai lagi.
- Dokumen yang diterima adalah PDF, DOCX, XLSX, dan TXT, maksimal `MAX_UPLOAD_MB`. Isi berkas diperiksa, dan dokumen bermakro atau terenkripsi ditolak.
- Berkas disimpan di `DOCUMENT_STORAGE_DIR` dengan nama UUID, tidak dienkripsi. Folder ini tidak masuk Git dan perlu dicadangkan bersama database.
- Body permintaan dibatasi 1 MB, kecuali unggah dokumen. Form unggah baru dibaca setelah login diperiksa.

Keterbatasan yang diketahui:

- Peran yang pernah dipakai akun terhapus tidak dapat dihapus, karena akun itu masih tercatat pada perannya.
- Reset password oleh administrator belum ada.
- Isi berkas tidak dipindai antivirus.

## Jawaban dan pengindeksan

![Alur RAG](docs/rag-flow.svg)

- Teks dokumen dibaca di proses terpisah dengan batas waktu, lalu dipotong per kalimat sampai 80 token. Potongan kecil membuat pencarian lebih tepat.
- Embedding dibuat di server dengan `paraphrase-multilingual-mpnet-base-v2`, sehingga isi dokumen tidak dikirim keluar untuk embedding. Model disimpan di `EMBEDDING_CACHE_DIR`.
- Pencarian hanya mencakup dokumen yang boleh dibaca pengguna. Filter hak akses berada di query database, sebelum potongan diurutkan berdasarkan kemiripan.
- Hanya potongan yang relevan, beserta potongan di sebelahnya, yang dikirim ke LLM. Email, nomor telepon, dan NIK disamarkan lebih dulu.
- LLM dipanggil lewat OpenRouter dengan `zdr: true` dan `data_collection: deny`, sehingga hanya provider yang tidak menyimpan data yang dipakai.
- Jawaban hanya diterima jika mengutip dokumen dengan nomor `[n]`. Nomor itu sesuai urutan `sources` pada respons. Selain itu, pengguna mendapat jawaban "tidak menemukan informasi".
- Pertanyaan tentang dokumen yang tidak boleh dibaca juga dijawab "tidak menemukan informasi", tanpa menyebut bahwa dokumen itu ada.
- Setiap pengguna dibatasi 3 pertanyaan yang diproses sekaligus dan `MAX_QUESTIONS_PER_HOUR` pertanyaan per jam.

Keterbatasan yang diketahui:

- Pencarian hanya memakai pertanyaan terakhir, belum memakai isi percakapan sebelumnya.
- Audit mencatat nama dokumen yang dikutip, belum mencatat potongan mana yang dikutip.
- Jawaban lama di riwayat tetap terlihat walaupun hak akses ke dokumennya sudah dicabut.
- Proses indeks berjalan di dalam server. Jika server berhenti, proses yang terputus ditandai gagal saat indeks dijalankan lagi.

## Audit dan pemantauan

![Alur audit dan pemantauan](docs/monitoring-flow.svg)

Terbuka untuk administrator dan auditor. Karyawan mendapat 403, dan penolakannya tercatat di audit.

| Endpoint | Fungsi |
|---|---|
| `GET /api/audit-logs` | Daftar log audit beserta jumlah per status |
| `GET /api/audit-logs/export` | Mengunduh log audit sebagai CSV, dengan filter yang sama |
| `GET /api/metrics` | Metrik kesehatan sistem dan aktivitas 24 jam terakhir |

Parameter `GET /api/audit-logs`:

| Parameter | Isi |
|---|---|
| `from`, `to` | Rentang waktu ISO 8601, keduanya inklusif. Tanpa zona waktu dianggap UTC, jadi frontend sebaiknya mengirim `+07:00` |
| `userId` | UUID pengguna |
| `action` | Salah satu aksi di bawah |
| `status` | `Berhasil`, `Gagal`, atau `Warning` |
| `search` | Nama, username, aksi, IP, atau isi detail |
| `sort`, `order` | `timestamp`, `user`, `action`, atau `status`, lalu `asc` atau `desc`. Bawaannya terbaru dulu |
| `limit`, `offset` | Halaman, maksimal 100 baris |

`counts` berisi jumlah per status dengan filter yang sama, kecuali filter status, sehingga kartu ringkasan tetap lengkap saat satu status dipilih.

Nilai `action`: `LOGIN_ATTEMPT`, `LOGOUT`, `ACCESS_DENIED`, `SECURITY_ALERT`, `QUERY`, `CHAT_DELETED`, `CLASSIFICATION_CREATED`, `CLASSIFICATION_DELETED`, `ROLE_CREATED`, `ROLE_UPDATED`, `ROLE_DELETED`, `USER_CREATED`, `USER_UPDATED`, `USER_DELETED`, `DOCUMENT_UPLOADED`, `DOCUMENT_VIEWED`, `DOCUMENT_UPDATED`, `DOCUMENT_DELETED`, `INDEX_STARTED`, `AUDIT_EXPORTED`, `AUDIT_PURGED`.

- Ekspor CSV dibatasi 50.000 baris, memakai BOM UTF-8 agar terbaca benar di Excel, dan tercatat sebagai `AUDIT_EXPORTED`. Sel yang diawali `=`, `+`, `-`, `@`, tab, atau CR diberi tanda kutip agar tidak dijalankan sebagai rumus.
- `GET /api/metrics` mengisi enam kartu Metrik Sistem: `activeUsers`, `database.status`, `vectorDb.status`, `llm.status`, `responseTime.averageMs`, dan `documents.indexed`. `responseTime` mengukur waktu menyusun jawaban oleh LLM, belum termasuk pencarian dokumen. Pertanyaan yang tidak menemukan dokumen tercatat 0 ms.
- Pengguna aktif adalah akun aktif yang punya sesi belum kedaluwarsa dan belum logout.
- Status LLM dihitung dari 20 pertanyaan terakhir dalam satu jam, tanpa memanggil OpenRouter. Status menjadi `Degraded` jika ada yang gagal, dan `Error` jika setengahnya atau lebih gagal.
- Aplikasi tidak memiliki hak UPDATE, DELETE, atau TRUNCATE pada `audit_logs`. Trigger tetap menolak perubahan walaupun dilakukan pemilik database.
- Log yang lebih tua dari `AUDIT_RETENTION_DAYS` dihapus dengan `python -m app.audit_retention`. Jalankan berkala, misalnya lewat cron setiap hari. Database menolak retensi di bawah 30 hari, dan setiap purge tercatat sebagai `AUDIT_PURGED`.

Keterbatasan yang diketahui:

- Metrik dihitung saat diminta. Tabel `system_metrics` belum diisi, sehingga riwayat metrik belum ada.
- Status basis data selalu `Online` jika respons diterima, karena login sendiri memerlukan database.
- Waktu respons belum mencakup pencarian dokumen, sehingga belum dapat langsung dibandingkan dengan target NFR-PERF-001 (95% pertanyaan di bawah 5 detik).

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
