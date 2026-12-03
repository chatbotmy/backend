# Deploy ke VPS

![Arsitektur deploy](deploy-flow.svg)

Backend berjalan dengan Docker Compose di satu VPS. Isinya Postgres dengan pgvector, API, proses retensi audit harian, dan Caddy sebagai reverse proxy dengan HTTPS otomatis. Hanya port 80 dan 443 yang terbuka. Database tidak dapat diakses dari luar.

| Service | Isi |
|---|---|
| `db` | PostgreSQL 17 dengan pgvector, data di volume `postgres_data` |
| `migrate` | Menjalankan `alembic upgrade head` dan `python -m app.db_roles`, lalu berhenti |
| `api` | Backend sebagai role `scca_api`, tanpa password pemilik database. Dokumen dan model di volume `storage` |
| `retention` | `python -m app.audit_retention` setiap 24 jam |
| `caddy` | HTTPS dan meneruskan `/api`, `/docs`, dan `/openapi.json` ke API |

## Kebutuhan

- VPS Ubuntu 24.04 dengan RAM minimal 2 GB, disarankan 4 GB. Model embedding sekitar 1 GB dan dimuat ke memori.
- Disk minimal 10 GB.
- Domain yang mengarah ke IP VPS. Tanpa domain sendiri, pakai `sslip.io`: VPS ber-IP `203.0.113.7` dapat memakai `203-0-113-7.sslip.io`.

## Langkah pertama kali

1. Buat VPS, lalu login dengan SSH.

2. Buka hanya port SSH, HTTP, dan HTTPS:

   ```bash
   sudo ufw allow OpenSSH
   sudo ufw allow 80,443/tcp
   sudo ufw allow 443/udp
   sudo ufw enable
   ```

3. Pasang Docker sesuai panduan resmi di https://docs.docker.com/engine/install/ubuntu/, lalu tambahkan user ke grup `docker`:

   ```bash
   sudo usermod -aG docker $USER
   ```

   Logout dan login lagi agar grupnya berlaku.

4. Ambil kode:

   ```bash
   git clone https://github.com/chatbotmy/backend.git
   cd backend
   ```

5. Buat `.env` dari contoh, lalu isi rahasianya. Semua nilai dibuat acak dengan huruf dan angka, sehingga aman dipakai di Compose:

   ```bash
   cp deploy/env.example .env
   chmod 600 .env
   sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 16)|" .env
   sed -i "s|^APP_DB_PASSWORD=.*|APP_DB_PASSWORD=$(openssl rand -hex 16)|" .env
   sed -i "s|^JWT_SECRET=.*|JWT_SECRET=$(openssl rand -hex 32)|" .env
   sed -i "s|^SEED_PASSWORD=.*|SEED_PASSWORD=Demo$(openssl rand -hex 10)|" .env
   nano .env
   ```

   Di `nano`, isi `DOMAIN` dan `LLM_API_KEY`. Tambahkan `https://<DOMAIN>` ke `APP_ORIGINS` jika frontend nanti disajikan dari domain yang sama.

6. Jalankan:

   ```bash
   docker compose -f compose.prod.yaml up -d --build
   ```

   Saat pertama kali, API mengunduh model embedding sekitar 1 GB, biasanya beberapa menit. Tunggu sampai `api` berstatus `healthy`:

   ```bash
   docker compose -f compose.prod.yaml ps
   ```

7. Buat akun demo. Di production, seed hanya berjalan dengan `--allow-production` dan `SEED_PASSWORD` minimal 16 karakter:

   ```bash
   docker compose -f compose.prod.yaml run --rm migrate python -m app.seed --allow-production
   ```

8. Periksa dari laptop:

   ```bash
   curl https://<DOMAIN>/api/health
   ```

   Dokumentasi API ada di `https://<DOMAIN>/docs`.

## Untuk pengembang frontend

Frontend tetap berjalan di laptop dengan `npm run dev`. Arahkan proxy Vite ke server:

```js
server: {
  proxy: {
    '/api': { target: 'https://<DOMAIN>', changeOrigin: true },
  },
},
```

Buka `http://localhost:5173/web/` di Chrome atau Edge. Origin `http://localhost:5173` sudah ada di `APP_ORIGINS` contoh. Cookie sesi memakai atribut `Secure`, dan Chrome menerimanya dari `localhost` walaupun tanpa HTTPS. Browser lain belum diuji.

Bagikan `SEED_PASSWORD` lewat pesan pribadi, bukan di grup atau repo.

## Perawatan

| Keperluan | Perintah |
|---|---|
| Memperbarui ke kode terbaru | `git pull && docker compose -f compose.prod.yaml up -d --build` |
| Melihat log API | `docker compose -f compose.prod.yaml logs -f api` |
| Mencadangkan database | `docker compose -f compose.prod.yaml exec -T db pg_dump -U scca chatbot > cadangan.sql` |
| Menjalankan retensi sekarang | `docker compose -f compose.prod.yaml run --rm migrate python -m app.audit_retention` |
| Menghentikan semua | `docker compose -f compose.prod.yaml down` |

`down -v` menghapus volume, termasuk database dan dokumen. Jangan memakainya kecuali memang ingin mulai dari nol.

Dokumen yang diunggah ada di volume `storage`. Cadangkan bersama database, karena isi indeks bergantung pada keduanya.

## Keamanan

- Server dapat diakses siapa pun. Siapa pun yang tahu `SEED_PASSWORD` dapat login sebagai admin, jadi ganti password itu jika pernah tersebar.
- Batasi pemakaian `LLM_API_KEY` di dashboard OpenRouter, misalnya dengan batas kredit.
- Jangan unggah dokumen perusahaan sungguhan ke server demo.
- `.env` di server tidak boleh di-commit.
