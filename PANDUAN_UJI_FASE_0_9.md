# 🧪 Panduan Menjalankan & Menguji Fitur Fase 0 – Fase 9 (`be-satpamku`)

Panduan ini berisi langkah praktis **step-by-step** untuk menjalankan dan memverifikasi seluruh fitur **Fase 0 hingga Fase 9** di 1 laptop menggunakan **Swagger UI (`/docs`)** dan **PowerShell** (tanpa perlu Postman dan tanpa butuh GPU).

> **Tip Menggunakan `/docs` (`http://127.0.0.1:8000/docs`) atau Postman:**
> 0. *(Opsional)* Jika lebih nyaman memakai Postman, tinggal import [Satpamku_BE_v1.postman_collection.json](file:///d:/semester_5/Satpamku%20Bengkod/be-satpamku/postman/Satpamku_BE_v1.postman_collection.json) (sudah auto-save token & UUID).
> 1. Seluruh endpoint API menggunakan prefix **`/api/v1`** (contoh: `/api/v1/auth/login`, `/api/v1/cameras`, `/api/v1/ws/alarms`), kecuali `GET /health` yang tetap di root.
> 2. Jalankan `POST /api/v1/auth/login` untuk mendapatkan `access_token`.
> 3. Klik tombol **Authorize** (ikon gembok di kanan atas), tempel tokennya, lalu klik **Authorize**.
> 4. Jika ingin ganti peran (misal dari `user` ke `super_admin`), cukup login lagi dengan akun tersebut lalu ganti token di tombol **Authorize**.

---

## Persiapan Awal (Prasyarat, `.venv`, Neon PostgreSQL, `.env`, & Docker)

**Prasyarat yang harus terpasang di laptop:**
- **Python 3.10+** (dites di Python 3.14)
- **Docker Desktop** (pastikan aplikasi Docker Desktop sudah **dibuka dan menyala**)
- *(Opsional)* `ffmpeg` di Windows jika ingin mengetes stream RTSP sungguhan tanpa container Docker (`--profile app`).

Jika baru pertama kali *clone* dan menjalankan project di laptop baru:

1. **Masuk ke folder `be-satpamku` & pasang dependensi:**
   ```powershell
   cd be-satpamku
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
2. **Siapkan Database Neon (`console.neon.tech`) *(atau minta `.env` tim)*:**
   - Jika pakai database bersama tim, cukup minta file `.env` yang sudah jadi dari ketua tim.
   - Jika buat sendiri di Neon (region **AWS Singapore `ap-southeast-1`**), di **Connection Details** salin 2 URL:
     - **Pooled (`-pooler`)** $\rightarrow$ `DATABASE_URL` (ubah awalan `postgresql://` menjadi `postgresql+asyncpg://`).
     - **Direct (tanpa `-pooler`)** $\rightarrow$ `DIRECT_DATABASE_URL` (ubah awalan `postgresql://` menjadi `postgresql+psycopg://`).
     - *(Biarkan parameter `?sslmode=require...` dari Neon apa adanya, kode sudah otomatis menyesuaikannya).*
3. **Salin & Isi `.env`:**
   ```powershell
   Copy-Item .env.example .env

   # Generate JWT_SECRET_KEY & RTSP_ENCRYPTION_KEY lalu salin ke .env
   .\.venv\Scripts\python.exe -c "import secrets; from cryptography.fernet import Fernet; print('JWT_SECRET_KEY=' + secrets.token_hex(32)); print('RTSP_ENCRYPTION_KEY=' + Fernet.generate_key().decode())"
   ```
   Tempel `DATABASE_URL`, `DIRECT_DATABASE_URL`, `JWT_SECRET_KEY`, dan `RTSP_ENCRYPTION_KEY` ke file `be-satpamku\.env`.

---

## Fase 0 — Fondasi, Docker, Neon & Health Check

1. **Nyalakan Docker (Redis, MinIO, MediaMTX):**
   ```powershell
   cd "d:\semester_5\Satpamku Bengkod\be-satpamku"
   docker compose up -d
   ```
2. **Jalankan migrasi Alembic ke Neon (jika belum):**
   ```powershell
   .\.venv\Scripts\alembic.exe upgrade head
   ```
3. **Nyalakan Server FastAPI (Terminal 1 — biarkan tetap menyala):**
   ```powershell
   .\.venv\Scripts\uvicorn.exe app.main:app --reload
   ```
4. **Verifikasi:** Buka `http://127.0.0.1:8000/health` atau jalankan `GET /health` di `/docs`.
   - **Hasil yang diharapkan:** `200 OK` dengan `{"status": "ok", ..., "database": "connected"}`.

---

## Fase 1 — Auth & RBAC (3 Role)

1. **Seed `super_admin` pertama (buka terminal baru jika belum pernah dijalankan):**
   ```powershell
   .\.venv\Scripts\python.exe -m tools.seed_admin --email admin@satpamku.id --name "Super Admin"
   ```
2. **Register akun pelanggan baru (`POST /api/v1/auth/register` di `/docs`):**
   ```json
   {
     "email": "user@example.com",
     "password": "Password123!",
     "full_name": "Budi Pelanggan"
   }
   ```
   - **Hasil:** `201 Created` dengan `"role": "user"`.
3. **Login (`POST /api/v1/auth/login`):**
   ```json
   {
     "email": "user@example.com",
     "password": "Password123!"
   }
   ```
   - **Hasil:** `200 OK` berisi `access_token` dan `refresh_token`.
4. **Cek Profil (`GET /api/v1/auth/me`):** Authorize pakai token user $\rightarrow$ muncul profil `user@example.com`.
5. **Uji RBAC:** Masih pakai token `user`, coba panggil `GET /api/v1/admin/stats` $\rightarrow$ harus ditolak **`403 Forbidden`**.

---

## Fase 2 — Katalog Model, Threshold & Audit Log

1. **Seed 5 model awal ke Neon (jika belum):**
   ```powershell
   .\.venv\Scripts\python.exe -m tools.seed_models
   ```
2. **Cek katalog sebagai `user` (`GET /api/v1/models`):**
   - **Hasil:** `200 OK`, hanya **4 model aktif** yang tampil (`zone_guard`, `behavior_guard`, `vadclip`, `suspect_attribution`). Model `fire` disembunyikan karena `is_active: false`. Catat `id` dari `vadclip`, `suspect_attribution`, dan `zone_guard`.
3. **Ganti Authorize ke `super_admin` (`admin@satpamku.id`):**
   - Panggil `GET /api/v1/admin/models` $\rightarrow$ tampil **5 model** termasuk `fire`.
   - Coba ubah threshold (`PATCH /api/v1/admin/models/{vadclip_id}/thresholds`):
     ```json
     {
       "default_config": { "anomaly_threshold": 0.58 },
       "reason": "Kalibrasi awal"
     }
     ```
   - Panggil `GET /api/v1/admin/audit-logs` $\rightarrow$ aksi `model.thresholds_update` otomatis tercatat permanen!

---

## Fase 3 — Manajemen Kamera, Tes Koneksi & Usulan Detektor

1. **Sebagai `user` — Tambah Kamera (`POST /api/v1/cameras`):**
   ```json
   {
     "name": "Kamera Gerbang",
     "rtsp_url": "rtsp://admin:rahasia123@192.168.1.10:554/stream1",
     "schedule": {},
     "zone_config": {}
   }
   ```
   - **Hasil:** `201 Created`. Perhatikan `rtsp_masked` menyamarkan password menjadi `rtsp://***:***@192.168.1.10:554/***` dan `approval_status: "pending"`. Catat `id` kamera (`<CAM_ID>`).
2. **Uji Validasi Ketergantungan Model (`PUT /api/v1/cameras/{camera_id}/models`):**
   - Coba pilih `suspect_attribution` sendirian:
     ```json
     { "model_ids": ["<ID_SUSPECT_ATTRIBUTION>"] }
     ```
     $\rightarrow$ **Ditolak `400 Bad Request`** (karena wajib bersama `vadclip`).
   - Pilih keduanya:
     ```json
     { "model_ids": ["<ID_VADCLIP>", "<ID_SUSPECT_ATTRIBUTION>"] }
     ```
     $\rightarrow$ **`200 OK`**.
3. **Sebagai `super_admin` — Tes Koneksi & Approve:**
   - `GET /api/v1/admin/cameras?status=pending` $\rightarrow$ kamera muncul di antrean.
   - `POST /api/v1/admin/cameras/{camera_id}/test` $\rightarrow$ menjalankan `ffprobe` + ambil 1 snapshot JPEG (jika URL dummy / `ffprobe` belum terpasang di Windows, akan mengembalikan `reachable: false` secara rapi tanpa crash).
   - `POST /api/v1/admin/cameras/{camera_id}/approve`:
     ```json
     { "review_note": "Kamera statis dan sudut pandang jelas" }
     ```
     $\rightarrow$ `approval_status` berubah menjadi `"approved"`.
4. **Usulan Detektor (`POST /api/v1/admin/cameras/{camera_id}/proposals`):**
   ```json
   { "model_id": "<ID_ZONE_GUARD>", "reason": "Area pagar rawan panjat" }
   ```
   - Balik ke token **`user`** $\rightarrow$ `GET /api/v1/cameras/{camera_id}/proposals` $\rightarrow$ `POST /api/v1/cameras/{camera_id}/proposals/{proposal_id}/respond` dengan `{"decision": "approved"}` $\rightarrow$ `zone_guard` otomatis ditambahkan ke kamera!

---

## Fase 4 — Billing Prototype (Quote, Checkout, Mock Pay & Manual Pay)

1. **Sebagai `user` — Hitung Harga (`POST /api/v1/billing/quote`):**
   ```json
   { "camera_ids": ["<CAM_ID>"], "months": 1 }
   ```
   - **Hasil:** `200 OK`, menampilkan rincian per model dan `total` (`base_fee: "0.00"`).
2. **Checkout (`POST /api/v1/billing/checkout`):**
   ```json
   { "camera_ids": ["<CAM_ID>"], "months": 1 }
   ```
   - **Hasil:** `201 Created` dengan `status: "unpaid"`. Catat `id` invoice (`<INV_ID>`).
3. **Bayar Mock (`POST /api/v1/billing/invoices/{invoice_id}/mock-pay`):**
   - **Hasil:** `200 OK`, `provider: "mock"`, `status: "success"`. Jika dipanggil lagi pada invoice yang sama $\rightarrow$ ditolak `400`.
   - Cek `GET /api/v1/billing/invoices/{invoice_id}` $\rightarrow$ `status` berubah menjadi `"paid"`.
4. *(Opsional)* **Manual Pay (`super_admin`):** Buat invoice baru lewat checkout, lalu sebagai `super_admin` panggil `POST /api/v1/admin/invoices/{invoice_id}/manual-pay` dengan `{"reason": "Verifikasi transfer manual"}` $\rightarrow$ tercatat di `audit_logs`.

---

## Fase 5 — Statistik Admin & Kelola Pelanggan

1. **Sebagai `super_admin` — Cek Statistik (`GET /api/v1/admin/stats`):**
   - **Hasil:** `200 OK` menampilkan `total_users`, `active_users`, `cameras_by_status`, `total_revenue_paid`, `unpaid_invoices_count`, `events_today`, `events_false_alarm`, dan `workers_by_status`.
2. **Daftar Pelanggan (`GET /api/v1/admin/customers`):**
   - Menampilkan daftar user beserta `camera_count` dan `unpaid_invoice_count`.
3. **Aktif/Nonaktifkan Pelanggan (`PATCH /api/v1/admin/customers/{user_id}/active`):**
   ```json
   { "is_active": true, "reason": "Verifikasi akun" }
   ```

---

## Fase 6 — Alarm Real-Time (Redis Streams + MinIO) & HITL Terpisah

1. **Kirim Alarm Simulasi Tanpa GPU (buka terminal baru):**
   ```powershell
   .\.venv\Scripts\python.exe -m tools.fake_worker --mode alarm --camera-id <CAM_ID> --cls Burglary --score 0.92
   ```
   - **Hasil di terminal:** `[MinIO] Bukti dummy diunggah...` dan `[Redis] Alarm simulasi dikirim ke 'events:alarms'`.
2. **Cek Event sebagai `user` (`GET /api/v1/events`):**
   - Event langsung muncul dari Neon lengkap dengan **`clip_url`** dan **`snapshot_url`** (*presigned URL* MinIO berumur 15 menit). Catat `<EVENT_ID>`.
3. **Feedback User (`PATCH /api/v1/events/{event_id}/feedback`):**
   ```json
   { "feedback": "false_alarm" }
   ```
   - Hanya mengubah `user_feedback`; kolom resmi `verified_label` tetap `null`.
4. **Validasi Resmi & Ekspor Dataset (`super_admin` / `admin_ops`):**
   - `PATCH /api/v1/admin/events/{event_id}/verify`:
     ```json
     {
       "verified_label": "true_alarm",
       "true_class": "Burglary",
       "true_suspect_track_id": 3,
       "reason": "Terlihat memanjat pagar"
     }
     ```
   - `GET /api/v1/admin/events/export-csv` $\rightarrow$ mengunduh file `labels.csv`.

---

## Fase 7 & Fase 8 — Distributed Worker & Scheduler (Simulasi 1 Laptop)

Pastikan server FastAPI (`uvicorn`) menyala, lalu siapkan **2 kamera tambahan lagi** (total **3 kamera** yang sudah `approved` + `desired_on: true` + sudah dibayar `mock-pay`).

1. **Daftarkan 2 Worker (`POST /api/v1/admin/workers` sebagai `super_admin`):**
   - **Worker B (IdeaPad — Priority 1):**
     ```json
     { "name": "worker-b", "gpu_name": "RTX 2050", "vram_total_mb": 4096, "max_cameras": 2, "priority": 1 }
     ```
     Salin `id`-nya (`<ID_B>`).
   - **Worker C (Legion — Priority 2):**
     ```json
     { "name": "worker-c", "gpu_name": "RTX 5060", "vram_total_mb": 8192, "max_cameras": 5, "priority": 2 }
     ```
     Salin `id`-nya (`<ID_C>`).
   *(Jika `worker-b` dan `worker-c` sudah terdaftar, cek UUID-nya di `GET /api/v1/admin/workers`).*
2. **Jalankan 2 Terminal Simulator Worker:**
   - **Terminal 2 (Worker B):**
     ```powershell
     .\.venv\Scripts\python.exe -m tools.fake_worker --mode worker --worker-id <ID_B> --vram-total 4096
     ```
   - **Terminal 3 (Worker C):**
     ```powershell
     .\.venv\Scripts\python.exe -m tools.fake_worker --mode worker --worker-id <ID_C> --vram-total 8192
     ```
3. **Uji 3 Skenario Distributed Computing:**
   - **A. Spillover (Penuh $\rightarrow$ Pindah):** Tunggu ~3–5 detik. Di Terminal 2 (`worker-b`) muncul 2 `[CMD] START_CAMERA` (`running=2`), sedangkan kamera ke-3 otomatis masuk ke Terminal 3 (`worker-c`, `running=1`). Cek buktinya di `GET /api/v1/admin/assignments?active_only=true`.
   - **B. Failover (Mati $\rightarrow$ Pindah Otomatis):** Tekan **`Ctrl+C`** di Terminal 2 (`worker-b`). Tunggu ~15–20 detik $\rightarrow$ di `GET /api/v1/admin/workers`, `worker-b` menjadi **`offline`**, dan Terminal 3 (`worker-c`) otomatis menerima 2 `START_CAMERA` pindahan (`running=3`).
   - **C. Scale-Down (`idle`):** Matikan semua kamera lewat `POST /api/v1/cameras/{camera_id}/toggle` (`{"desired_on": false}`). Terminal 3 menerima `STOP_CAMERA` dan statusnya mengecil menjadi **`status=idle, running=0, vram=0/8192MB`**.

---

## Fase 9 — Hardening, Live URL & Jalur Produksi

1. **Uji On-Demand Live URL (`GET /api/v1/cameras/{camera_id}/live-url` sebagai `user`):**
   - Jika kamera sudah `approved`, mengembalikan `{"camera_id": "...", "webrtc_url": "http://localhost:8889/cam_<id>/whep"}`.
2. **Uji Rate Limiter (`POST /api/v1/auth/login`):**
   - Kirim login salah lebih dari **10 kali dalam 60 detik** $\rightarrow$ otomatis diblokir dengan **`429 Too Many Requests`**.
3. **Jalankan Seluruh Automated Test Suite:**
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -v
   ```
   - **Hasil yang diharapkan:** **`16 passed`**.
4. **Jalankan Full Container Mode (Opsional, termasuk `ffmpeg` di dalam Docker):**
   ```powershell
   docker compose --profile app up -d --build
   ```

---

## 🛠️ Troubleshooting Cepat (Jika Teman Menemui Kendala)

| Kendala | Penyebab & Solusi |
| :--- | :--- |
| **`Activate.ps1` diblokir PowerShell (*execution policy*)** | Tidak perlu aktivasi venv; cukup panggil langsung `.\.venv\Scripts\python.exe` dan `.\.venv\Scripts\uvicorn.exe` (atau jalankan `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`). |
| **`docker compose up -d` error koneksi pipe** | **Docker Desktop** belum dibuka atau masih proses *starting*. Buka Docker Desktop hingga statusnya *Engine running*. |
| **`alembic upgrade head` gagal / timeout** | Pastikan internet aktif (untuk Neon) dan `DIRECT_DATABASE_URL` di `.env` memakai URL **Direct** (tanpa `-pooler`) dengan awalan `postgresql+psycopg://`. |
| **`429 Too Many Requests` saat login di `/docs`** | Terkena Rate Limiter (maks 10x/menit per IP). Tunggu 60 detik atau reset key Redis: `docker exec satpamku-redis redis-cli FLUSHDB`. |
| **Ingin jalan *offline* tanpa internet / tanpa Neon** | Jalankan `docker compose --profile local-db up -d`, lalu aktifkan baris `DATABASE_URL` & `DIRECT_DATABASE_URL` lokal yang ada di `.env.example`. |
