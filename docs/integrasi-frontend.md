# Panduan integrasi frontend

![Alur integrasi frontend](integration-flow.svg)

Panduan ini untuk mengganti store mock di `chatbotmy/web` dengan API backend.

## Menjalankan backend di laptop

Backend berjalan di Docker dengan konfigurasi yang sama seperti server sungguhan, termasuk HTTPS dan cookie `Secure`. Python tidak perlu dipasang.

1. Pasang Docker Desktop dan pastikan sedang berjalan. Siapkan RAM kosong sekitar 3 GB dan disk sekitar 3 GB.
2. Ambil kode backend, lalu salin contoh konfigurasi lokal menjadi `.env`:

   ```bash
   git clone https://github.com/chatbotmy/backend.git
   cd backend
   cp deploy/local.env.example .env
   ```

   Di Windows PowerShell, ganti `cp` dengan `copy`. Isi `LLM_API_KEY` dengan key OpenRouter milikmu sendiri jika ingin menguji jawaban chatbot. Tanpa key, semua fitur lain tetap berjalan, tetapi pertanyaan yang menemukan dokumen dijawab 503.

3. Jalankan backend, lalu buat akun demo:

   ```bash
   docker compose -f compose.prod.yaml up -d --build
   docker compose -f compose.prod.yaml run --rm migrate python -m app.seed --allow-production
   ```

   Start pertama mengunduh model embedding sekitar 1 GB, kira-kira 3 menit. Cek dengan `docker compose -f compose.prod.yaml ps` sampai `api` berstatus `healthy`. Start berikutnya sekitar 15 detik.

4. Akun demo ada di README bagian "Akun demo". Passwordnya `SEED_PASSWORD` di `.env`, yaitu `DemoLokal2026abc`.

Backend hanya dapat diakses dari laptop itu sendiri, di `https://localhost:8443`. Dokumentasi API ada di `https://localhost:8443/docs`. Browser akan memperingatkan sertifikatnya, karena sertifikat itu dibuat sendiri oleh Caddy untuk `localhost`.

| Keperluan | Perintah |
|---|---|
| Menghentikan | `docker compose -f compose.prod.yaml down` |
| Melihat log API | `docker compose -f compose.prod.yaml logs -f api` |
| Memperbarui setelah `git pull` | `docker compose -f compose.prod.yaml up -d --build` |
| Menghapus semua data dan mulai dari nol | `docker compose -f compose.prod.yaml down -v` |

Jika port 8080 atau 8443 sudah dipakai aplikasi lain, ganti `HTTP_PORT` dan `HTTPS_PORT` di `.env`, lalu sesuaikan target proxy di bawah.

## Menyambungkan Vite

Tambahkan proxy di `vite.config.js`, sehingga browser hanya melihat satu origin dan cookie sesi ikut terkirim:

```js
export default defineConfig({
  base: '/web/',
  plugins: [vue()],
  server: {
    proxy: {
      '/api': { target: 'https://localhost:8443', changeOrigin: true, secure: false },
    },
  },
})
```

`secure: false` diperlukan karena sertifikat lokal tadi. Jangan memakai pengaturan ini untuk server sungguhan.

Buka frontend lewat `http://localhost:5173/web/` di Chrome atau Edge. Origin `http://localhost:5173` sudah ada di `APP_ORIGINS`. Jika memakai alamat lain, tambahkan alamat itu ke `APP_ORIGINS` di `.env` backend lalu jalankan ulang `up -d`, karena POST, PUT, dan DELETE dari origin yang tidak terdaftar ditolak dengan 403.

Jika backend kelak di-deploy ke server, ganti target proxy dengan `{ target: 'https://<domain-server>', changeOrigin: true }`. Lihat [deploy.md](deploy.md).

## Memanggil API

Sesi disimpan di cookie HttpOnly `scca_session`. Frontend tidak menyimpan token, dan JavaScript tidak dapat membaca cookie itu. Karena origin-nya sama, `fetch` biasa sudah mengirim cookie.

```js
export class ApiError extends Error {
  constructor(status, body) {
    super(body?.message ?? 'Terjadi kesalahan.')
    this.status = status
    this.fields = body?.fields ?? []
    this.body = body
  }
}

export async function api(path, { method = 'GET', json, form } = {}) {
  const response = await fetch(`/api${path}`, {
    method,
    headers: json ? { 'Content-Type': 'application/json' } : undefined,
    body: json ? JSON.stringify(json) : form,
  })
  if (response.status === 204) return null
  const body = await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(response.status, body)
  return body
}
```

Semua error berbentuk `{ "message": "...", "fields": ["..."] }`. `message` sudah berbahasa Indonesia dan dapat langsung ditampilkan di toast. `fields` hanya ada pada 422 dan berisi nama field yang salah, sehingga input itu bisa ditandai merah.

| Status | Arti | Yang dilakukan frontend |
|---|---|---|
| 401 | Belum login atau sesi habis (60 menit) | Kosongkan state login, arahkan ke `/login` |
| 403 | Jenis akun tidak boleh membuka endpoint ini | Tampilkan `message`. Penolakan tercatat di audit |
| 404 | Data tidak ditemukan atau bukan milik pengguna | Tampilkan `message`, muat ulang daftar |
| 409 | Bentrok, misalnya username sudah dipakai | Tampilkan `message`, tandai `fields` |
| 413 | Berkas terlalu besar | Tampilkan `message` |
| 422 | Data tidak valid | Tandai `fields` |
| 429 | Terlalu sering login atau bertanya | Tampilkan `message`, minta coba lagi nanti |
| 503 | Layanan jawaban sedang gagal | Lihat bagian Percakapan |

## Login dan sesi (`authStore.js`)

| Fungsi mock | Ganti dengan |
|---|---|
| `loginWithCredentials(username, password)` | `POST /api/login` dengan `{ username, password }`. Arahkan ke `redirectTo` dari respons |
| `logoutUser()` | `POST /api/logout`, lalu arahkan ke `/login` |
| `localStorage` `auth_user` | `GET /api/me` saat aplikasi dibuka. 200 berarti masih login, 401 berarti belum |
| `loginAs`, `switchRole`, `demoAccounts`, tebakan dari username | Hapus. Jenis akun hanya ditentukan backend |

Respons login berbentuk `{ user, redirectTo }`, sedangkan `/api/me` langsung berisi objek pengguna. Objek pengguna berisi `userId`, `username`, `name`, `email`, `department`, `role`, `roleType`, dan `initial`. Jadi setelah login, jenis akun ada di `res.user.roleType`, bukan `res.roleType`. Nilai `roleType` sama dengan yang dipakai router: `user`, `admin`, atau `auditor`.

Router guard sebaiknya menunggu `GET /api/me` selesai sebelum memeriksa `meta.roles`. Pemeriksaan di frontend hanya untuk tampilan. Backend tetap menolak akses yang tidak sah.

## Percakapan (`chatStore.js`)

Hanya akun karyawan yang dapat bertanya. Admin dan auditor mendapat 403, sehingga route `/chat` sebaiknya hanya untuk `user`.

| Fungsi mock | Ganti dengan |
|---|---|
| `sendMessage(text)` | `POST /api/chat` dengan `{ question, historyId }`. Kirim `historyId: null` untuk percakapan baru |
| `createNewChat()` | Cukup kosongkan pesan di layar. Percakapan baru dibuat saat pertanyaan pertama dikirim |
| `historyList` | `GET /api/chat/history?limit=50&offset=0`, hasilnya di `items` |
| `selectSession(id)` | `GET /api/chat/history/{historyId}`, pesannya di `messages` |
| `deleteSession(id)` | `DELETE /api/chat/history/{historyId}` |
| `giveFeedback(type, index)` | `PUT /api/chat/messages/{messageId}/feedback` dengan `{ rating: 'up' }`, `{ rating: 'down' }`, atau `{ rating: null }` untuk membatalkan |
| `services/aiService.js` | Hapus. Jawaban dibuat di backend |

Respons `POST /api/chat` berisi `historyId` dan `message`. `message` berisi `messageId`, `question`, `answer`, `feedback`, `responseTimeMs`, `createdAt`, dan `sources`.

- `[1]`, `[2]`, dan seterusnya di dalam `answer` merujuk ke `sources[0]`, `sources[1]`, dan seterusnya. Setiap sumber berisi `documentName` dan `similarityScore`.
- Jika tidak ada dokumen yang relevan atau boleh dibaca, `answer` berisi kalimat "tidak menemukan informasi" dan `sources` kosong. Backend sengaja tidak membedakan dokumen yang tidak ada dengan dokumen yang tidak boleh dibaca.
- 503 berarti pertanyaan sudah tersimpan tetapi jawabannya gagal dibuat. Respons berisi `historyId` dan `messageId`, sehingga percakapan tetap bisa dibuka dan pertanyaan bisa dikirim ulang.
- 429 berarti pengguna sedang menunggu 3 jawaban sekaligus atau sudah bertanya 60 kali dalam satu jam.
- Pertanyaan maksimal 2.000 karakter.

## Pengguna (`userStore.js`)

| Fungsi mock | Ganti dengan |
|---|---|
| `users`, `searchQuery`, `filterRole` | `GET /api/admin/users?search=&roleId=&status=&limit=50&offset=0` |
| `addUser(data)` | `POST /api/admin/users` dengan `{ name, email, roleId, department, username, password }` |
| `updateUser(id, data)` | `PUT /api/admin/users/{userId}` dengan `{ name, email, roleId, department, status }` |
| `toggleUserStatus(id)` | `PUT /api/admin/users/{userId}` dengan seluruh field, hanya `status` yang diganti menjadi `Aktif` atau `Nonaktif` |
| `deleteUser(id)` | `DELETE /api/admin/users/{userId}` |

- PUT mengganti seluruh data, bukan sebagian. Kirim `name`, `email`, `roleId`, `department`, dan `status` setiap kali. `department` yang tidak dikirim akan dikosongkan.
- Form tambah pengguna wajib punya input password: minimal 8 karakter, berisi huruf dan angka, dan hanya boleh memakai simbol `@$!%*#?&`.
- Username 4 sampai 15 karakter, berisi huruf, angka, dan garis bawah.
- Filter peran memakai `roleId` dari `GET /api/admin/roles`, bukan nama peran.
- Daftar hanya berisi akun karyawan. Akun admin dan auditor tidak dapat diubah lewat API.
- Menghapus pengguna menyembunyikan akunnya, tetapi riwayat percakapan dan jejak auditnya tetap ada. Teks dialog konfirmasi perlu disesuaikan.

## Peran dan izin (`roleStore.js`, `masterStore.js`)

Izin akses sebuah peran adalah daftar klasifikasi dokumen. Tidak ada tabel izin terpisah, sehingga `masterState.permissions` dan halaman Master Permissions memakai data klasifikasi.

| Fungsi mock | Ganti dengan |
|---|---|
| `roles` | `GET /api/admin/roles`. Setiap peran berisi `permissions` dan `members` |
| `addRole(data)` | `POST /api/admin/roles` dengan `{ name, description, classificationIds }` |
| `updateRole(id, data)` | `PUT /api/admin/roles/{roleId}` dengan isi yang sama. Kirim seluruh `classificationIds`, karena daftar lama diganti |
| `deleteRole(id)` | `DELETE /api/admin/roles/{roleId}`. 409 jika masih ada akun yang memakai peran itu |
| `masterPermissionsList` | Nama dari `GET /api/admin/classifications` |
| `classifications` | `GET /api/admin/classifications` |
| `addMasterClassification(data)` | `POST /api/admin/classifications` dengan `{ name, description, level }` |
| `deleteMasterClassification(id)` | `DELETE /api/admin/classifications/{classificationId}`. 409 jika masih dipakai dokumen |
| `addMasterPermission`, `deleteMasterPermission` | Arahkan ke fungsi klasifikasi di atas, atau sembunyikan tombolnya |

`level` bernilai `Low`, `Medium`, `High`, atau `Critical`. Untuk membaca dokumen berklasifikasi `Critical`, peran harus memiliki klasifikasi itu.

## Dokumen (`documentStore.js`)

| Fungsi mock | Ganti dengan |
|---|---|
| `documents`, `searchQuery` | `GET /api/admin/documents?search=&classificationId=&limit=50&offset=0` |
| `addDocument(data)` | `POST /api/admin/documents` sebagai `multipart/form-data` |
| Ubah klasifikasi | `PUT /api/admin/documents/{documentId}` dengan `{ classificationIds }` |
| `deleteDocument(id)` | `DELETE /api/admin/documents/{documentId}` |
| Unduh berkas | `GET /api/admin/documents/{documentId}/file`. Berkas dikirim sebagai unduhan, dan setiap pembukaan tercatat sebagai `DOCUMENT_VIEWED` |
| `startIndexing()` | `POST /api/admin/documents/index`, lalu polling `GET /api/admin/index-jobs?limit=1` |

Unggah dokumen dengan field `file` dan satu `classificationIds` untuk setiap klasifikasi:

```js
const form = new FormData()
form.append('file', file)
for (const id of classificationIds) form.append('classificationIds', id)
await api('/admin/documents', { method: 'POST', form })
```

- Jangan set header `Content-Type` sendiri. Browser yang mengisinya beserta boundary.
- Jenis berkas yang diterima adalah PDF, DOCX, XLSX, dan TXT, maksimal 25 MB. Hapus `.xls` dari atribut `accept`.
- `size` di mock diganti `sizeBytes`, sehingga frontend perlu memformat ukurannya sendiri. `uploadDate` diganti `uploadedAt`.
- `indexStatus` bernilai `PENDING`, `INDEXING`, `INDEXED`, atau `FAILED`.

Pengindeksan berjalan di latar dan langsung dijawab 202 dengan `jobId`. Polling `GET /api/admin/index-jobs?limit=1` setiap 2 detik sampai `status` bukan lagi `RUNNING`. Hasil akhirnya `SUCCESS` atau `FAILED`, dengan `documentsProcessed` dan `errorMessage`. Backend tidak mengetahui persentase kemajuan, jadi ganti progress bar palsu di mock dengan indikator berjalan dan jumlah dokumen yang sudah diproses. 409 berarti pengindeksan lain sedang berjalan.

## Log audit (`auditStore.js`)

Terbuka untuk admin dan auditor.

| Fungsi mock | Ganti dengan |
|---|---|
| `logs`, `searchQuery`, `activeFilter` | `GET /api/audit-logs?search=&status=&limit=20&offset=0` |
| Kartu Total, Berhasil, Gagal, Warning | `counts.all`, `counts.berhasil`, `counts.gagal`, `counts.warning` |
| `toggleSort(field)` | `sort=timestamp`, `user`, `action`, atau `status`, dengan `order=asc` atau `desc` |
| Pagination | `limit`, `offset`, dan `total` |
| `downloadLogsAsCsv`, `exportLogs` | Tautan ke `GET /api/audit-logs/export` dengan filter yang sama |
| `recordAuditLog` | Hapus. Backend mencatat sendiri |

- Kolom mock `timestamp`, `user`, `username`, `detailText`, `ipAddress`, `status` menjadi `timestamp`, `name`, `username`, `detail`, `ipAddress`, `status`. `id` menjadi `logId`.
- `name` dapat `null` jika username tidak dikenal, misalnya pada login gagal. Tampilkan `username` sebagai gantinya.
- `status` bernilai `Berhasil`, `Gagal`, atau `Warning`, sama dengan tombol filter.
- `counts` tidak terpengaruh filter status, sehingga keempat kartu tetap terisi saat satu status dipilih.
- `action` dikirim sebagai kode. Contoh label: `QUERY` "Query submitted", `LOGIN_ATTEMPT` "Login attempt", `ACCESS_DENIED` "Akses Ditolak", `DOCUMENT_VIEWED` "Document View". Daftar lengkap kode ada di README.
- Filter waktu memakai `from` dan `to`, keduanya inklusif. Kirim dengan zona waktu, misalnya `2026-12-01T00:00:00+07:00` sampai `2026-12-01T23:59:59+07:00`.

Ekspor dapat ditolak dengan 422, misalnya jika hasilnya lebih dari 50.000 baris. Karena itu unduh lewat `fetch`, supaya pesan error tetap bisa ditampilkan di toast:

```js
export async function exportAuditLogs(filters) {
  const response = await fetch(`/api/audit-logs/export?${new URLSearchParams(filters)}`)
  if (!response.ok) throw new ApiError(response.status, await response.json().catch(() => null))
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = 'audit-log.csv'
  link.click()
  URL.revokeObjectURL(url)
}
```

## Metrik sistem (`SystemMetricsView.vue`)

`GET /api/metrics` mengisi keenam kartu:

| Kartu | Field |
|---|---|
| Pengguna Aktif | `activeUsers` |
| Status Basis Data | `database.status` |
| Vektor Embeddings | `vectorDb.status` (`Healthy`, `Degraded`, `Empty`) |
| Layanan Model AI | `llm.status` (`Running`, `Degraded`, `Error`, `Not configured`) |
| Rerata Respon Bot | `responseTime.averageMs`, dibagi 1000 untuk detik. `null` jika belum ada data |
| Dokumen Terindeks | `documents.indexed` |

Tanda centang hijau cocok untuk `Online`, `Healthy`, dan `Running`. Status lain sebaiknya diberi warna peringatan. `last24h` berisi aktivitas 24 jam terakhir jika ingin ditampilkan.

## Keamanan

- `src/services/aiService.js` berisi API key LLM di repo publik. Hapus berkas itu dan cabut key-nya di dashboard provider. Menghapus dari Git saja tidak cukup, karena key tetap ada di riwayat commit.
- Jangan menaruh key apa pun di variabel `VITE_`. Semua nilai `VITE_` ikut terkirim ke browser.
- Jangan menyimpan data login di `localStorage`. Gunakan `GET /api/me`.

## Keputusan yang masih terbuka

- Pertanyaan tentang dokumen yang tidak boleh dibaca dijawab "tidak menemukan informasi", bukan "Akses Ditolak" seperti di mock. Tujuannya agar keberadaan dokumen rahasia tidak terungkap.
- Menghapus pengguna tidak menghapus riwayat percakapannya, sedangkan dialog di mock menyatakan sebaliknya.
- Reset password oleh admin belum ada.
