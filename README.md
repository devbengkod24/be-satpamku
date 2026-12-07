# 🛡️ Satpamku Backend — Control Plane & Distributed Scheduler

**`be-satpamku`** adalah layanan **Backend Control Plane** untuk platform **Satpamku (Smart CCTV EWS Multi-Pelanggan)**. Backend ini mengelola autentikasi & RBAC 3 peran, katalog model AI, manajemen & validasi kamera CCTV (enkripsi RTSP + tes `ffprobe`/snapshot), billing prepaid, penerimaan alarm _real-time_ (Redis Streams + MinIO + WebSocket), validasi Human-in-the-Loop (HITL), serta **Distributed Scheduler** untuk membagi beban ke beberapa GPU Worker (_spillover, auto-failover, dan scale-down_).

> **Catatan Arsitektur:** Backend ini **tidak** menjalankan inferensi AI maupun _decoding_ video berat. Seluruh proses AI (`YOLO26`, `BoxMOT`, `OSNet Re-ID`, `VadCLIP`, `ZoneGuard`, `BehaviorGuard`) dijalankan oleh **AI Worker** terpisah, sementara penarikan stream CCTV dilakukan **1 kali saja** melalui **MediaMTX**.

---

## 🏗️ Arsitektur Sistem

```mermaid
flowchart LR
    FE["FE: React + Vite / Vercel"] -->|HTTP REST / WS /api/v1/ws/alarms| BE["BE: FastAPI (Main Server A / Yoga)"]
    FE -->|WebRTC WHEP saat card diklik| MTX["MediaMTX (1x Pull RTSP)"]
    CAM["Kamera RTSP / Simulasi MP4"] --> MTX
    MTX -->|RTSP 24/7| WB["Worker B: IdeaPad RTX 2050<br/>(priority=1, Fill-First)"]
    MTX -->|RTSP 24/7| WC["Worker C: Legion RTX 5060<br/>(priority=2, Spillover)"]
    BE <-->|SQLAlchemy Async + Alembic| PG[("PostgreSQL / Neon")]
    BE <-->|Heartbeat TTL 15s, Cmd/ACK, Streams| REDIS[("Redis 7")]
    WB & WC <-->|Heartbeat, Cmd/ACK, events:alarms| REDIS
    WB & WC -->|Upload clip & snapshot| MINIO[("MinIO S3 Storage")]
    BE -->|Presigned URL 15 mnt| MINIO
```

---

## 🧰 Tech Stack Lengkap

| Layer                 | Teknologi                                                                 | Peran & Detail Teknis                                                                                                                                                        |
| :-------------------- | :------------------------------------------------------------------------ | :--------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Web Framework**     | **FastAPI** + **Uvicorn**                                                 | REST API async, WebSocket (`/api/v1/ws/alarms`), Swagger UI (`/docs`), `CORSMiddleware`, dan `lifespan` untuk background loops.                                                     |
| **Database**          | **PostgreSQL 16 (Neon / Docker)**                                         | **Neon Serverless** untuk dev tim jarak jauh & produksi; tersedia juga `postgres:16-alpine` di `docker-compose.yml` (`--profile local-db`) untuk mode _offline_ LAN.         |
| **ORM & Driver DB**   | **SQLAlchemy 2.0 Async** (`asyncpg` + `psycopg` v3)                       | `asyncpg` dipakai oleh FastAPI dengan `pool_pre_ping=True` dan `statement_cache_size=0` (kompatibel PgBouncer `-pooler` Neon). `psycopg` dipakai oleh Alembic.               |
| **Migrasi DB**        | **Alembic**                                                               | Mengelola 12 tabel schema secara terversi menggunakan `DIRECT_DATABASE_URL` (koneksi _direct_ Neon tanpa pooler).                                                            |
| **Validasi & Config** | **Pydantic v2** + `pydantic-settings`                                     | Validasi request/response, `EmailStr` (`email-validator`), dan pembacaan `.env` terpusat.                                                                                    |
| **Keamanan & Auth**   | **PyJWT** (`HS256`) + **Argon2** (`pwdlib`) + **Fernet** (`cryptography`) | Access & refresh token JWT, hash password Argon2, enkripsi URL RTSP ke kolom `bytea`, proteksi SSRF, dan Rate Limiter berbasis Redis.                                        |
| **Message Broker**    | **Redis 7** (`redis.asyncio`)                                             | 1) Worker Heartbeat Hash (`TTL 15 dtk`), 2) Command Queue & ACK (`Redis Streams`), 3) Stream alarm `events:alarms` (consumer group `be`), 4) Leader lock `scheduler:leader`. |
| **Object Storage**    | **MinIO** (S3-Compatible)                                                 | Menyimpan bukti `clip.mp4` & `snapshot.jpg`, diakses lewat **presigned URL** (15 menit), dilengkapi aturan retensi otomatis **30 hari**.                                     |
| **Streaming Gateway** | **MediaMTX** + **`ffmpeg` / `ffprobe`**                                   | 1x pull RTSP kamera $\rightarrow$ WebRTC (`WHEP`) untuk FE _on-demand_ & RTSP untuk AI Worker; `ffprobe`/`ffmpeg` untuk tes koneksi & 1 snapshot admin.                      |
| **Testing**           | **Pytest** + FastAPI `TestClient` + `httpx`                               | 16 pengujian otomatis (_unit & integration_) mencakup Fase 0 sampai Fase 9.                                                                                                  |

---

## ✨ Fitur Utama

1. **Autentikasi & RBAC 3 Peran (`super_admin`, `admin_ops`, `user`):**
   - Registrasi publik selalu ber-role `user`; `super_admin` pertama dibuat lewat CLI `tools/seed_admin.py`.
   - Rate limiter otomatis (`429 Too Many Requests`) pada `/api/v1/auth/login` dan `/api/v1/auth/register`.
2. **Katalog Model AI, Threshold & Audit Log Permanen:**
   - 5 model awal (`zone_guard`, `behavior_guard`, `vadclip`, `suspect_attribution` dengan prasyarat `vadclip`, dan `fire` nonaktif).
   - `super_admin` dapat mengubah harga dan _threshold_ (`default_config`); seluruh aksi penting tercatat di tabel `audit_logs` (_immutable_).
3. **Manajemen Kamera, Enkripsi RTSP, Tes Koneksi & Usulan Detektor:**
   - URL RTSP dienkripsi dengan Fernet dan tidak pernah dikembalikan utuh di API response (`rtsp_masked`).
   - Tes koneksi otomatis via `ffprobe` (RTSP, codec, resolusi, FPS) + ambil **1 snapshot JPEG** untuk checklist manual admin, lengkap dengan proteksi **SSRF**.
   - **Usulan Detektor (`detector_proposals`):** Admin dapat mengusulkan penambahan model deteksi pada kamera user, dan aktif setelah disetujui pemilik kamera.
   - **On-Demand Live URL:** `GET /api/v1/cameras/{id}/live-url` mengembalikan URL WebRTC MediaMTX saat card kamera diklik.
4. **Billing Prototype (Opsi B + Siap Prorata/Dunning):**
   - `PricingService.quote` menghitung biaya per model per kamera (`base_fee = 0`), _checkout_ invoice, `mock-pay` (memperpanjang `paid_until` +30 hari/bulan), serta `manual-pay` khusus `super_admin` dengan alasan wajib.
   - Kolom `billing_anchor_day`, `is_prorata`, `prorata_days`, dan `dunning_stage` sudah disiapkan di skema DB.
5. **Statistik Admin & Kelola Pelanggan:**
   - `GET /api/v1/admin/stats` menyajikan agregat user, kamera per status, total pendapatan lunas, tagihan belum bayar, event hari ini, alarm palsu, dan status worker.
6. **Alarm Real-Time & HITL Terpisah:**
   - Consumer Redis Streams `events:alarms` menyimpan event ke PostgreSQL dan langsung menyiarkan ke pemilik kamera & admin via WebSocket (`/api/v1/ws/alarms?token=<JWT>`).
   - **HITL Terpisah:** Pemilik kamera mengisi `user_feedback` (`true_alarm`/`false_alarm`), sedangkan `admin_ops`/`super_admin` mengisi validasi resmi (`verified_label`, `true_class`, `true_suspect_track_id`, mendukung _bulk-verify_) dan mengekspor dataset **`labels.csv`**.
7. **Distributed Worker Registry & Scheduler (Fill-First):**
   - **Heartbeat TTL 15 detik:** Worker yang berhenti mengirim heartbeat otomatis ditandai `offline`.
   - **Fill-First Placement:** Mengisi worker dengan `priority` terkecil (`worker-b` IdeaPad) hingga batas `max_cameras` atau VRAM 85%, lalu melimpahkan sisanya (_spillover_) ke `worker-c` (Legion).
   - **Auto-Failover & Scale-Down:** Saat worker `offline`, seluruh kameranya otomatis dipindahkan ke worker aktif lain. Saat kamera dimatikan/habis masa aktif/di luar jadwal, worker menghentikan stream dan berubah menjadi `idle` (memicu interface `provisioner.stop_instance()`).

---

## 📁 Struktur Direktori

```text
be-satpamku/
├── alembic/                    # Skrip migrasi database (DIRECT_DATABASE_URL)
├── app/
│   ├── main.py                 # Entrypoint FastAPI, CORS, & lifespan background tasks
│   ├── db_models.py            # Impor terpusat 12 model ORM untuk Alembic
│   ├── api/
│   │   └── v1.py               # Aggregator router versi /api/v1
│   ├── core/
│   │   ├── config.py           # Konfigurasi Settings (.env)
│   │   ├── database.py         # Async engine + Neon pooler/SSL handler
│   │   ├── deps.py             # get_current_user & require_roles RBAC 3 peran
│   │   ├── logging_config.py   # Format logging terstruktur
│   │   ├── rate_limit.py       # Rate limiter auth (Redis + fallback memori)
│   │   └── security.py         # Argon2, JWT, & enkripsi Fernet RTSP
│   ├── infra/
│   │   ├── mediamtx_client.py  # Sinkronisasi path RTSP & WebRTC URL MediaMTX
│   │   ├── minio_client.py     # Upload, presigned URL 15 mnt, & retensi 30 hari
│   │   ├── provisioner.py      # Interface WorkerProvisioner (siap Cloud GPU)
│   │   ├── redis_client.py     # Koneksi async Redis & helper Consumer Group
│   │   └── rtsp_probe.py       # Proteksi SSRF, ffprobe, & snapshot ffmpeg
│   └── modules/
│       ├── admin_stats/        # GET /api/v1/admin/stats & aktif/nonaktif pelanggan
│       ├── audit/              # AuditLogService & GET /api/v1/admin/audit-logs
│       ├── auth/               # Register, login, refresh, /api/v1/auth/me
│       ├── billing/            # PricingService, quote, checkout, mock/manual pay
│       ├── cameras/            # CRUD kamera, model, test, approve/reject, proposals
│       ├── detection_models/   # Katalog model, harga, & thresholds
│       ├── events/             # Consumer Redis Streams, WS /api/v1/ws/alarms, HITL, CSV
│       ├── scheduler/          # Reconcile loop, Fill-First, failover, scale-down
│       ├── users/              # Model, repository, & schema user
│       └── workers/            # Worker registry, heartbeat sync, & assignments
├── tests/                      # 17 automated tests (test_fase0.py .. test_fase9_hardening.py)
├── postman/
│   └── Satpamku_BE_v1.postman_collection.json  # Collection Postman siap pakai (auto-save token & ID)
├── tools/
│   ├── seed_admin.py           # CLI seed super_admin pertama
│   ├── seed_models.py          # CLI seed 5 model deteksi awal
│   └── fake_worker.py          # Simulator alarm & distributed worker tanpa GPU
├── Dockerfile                  # Container BE Python 3.12 + ffmpeg
├── docker-compose.yml          # Redis, MinIO, MediaMTX (+ optional postgres & be)
├── DEPLOY_AND_WORKER_GUIDE.md  # Panduan Yoga + Cloudflare Tunnel + LAN 3 Laptop
├── requirements.txt
└── .env.example
```

---

## 🗄️ Skema Database (12 Tabel)

| Tabel                | Peran                                                                                                                                    |
| :------------------- | :--------------------------------------------------------------------------------------------------------------------------------------- |
| `users`              | Akun pengguna, `role` (`super_admin\|admin_ops\|user`), dan `billing_anchor_day`.                                                        |
| `detection_models`   | Katalog fitur deteksi, harga, `vram_cost_mb`, `default_config` (thresholds), dan `requires_model_id`.                                    |
| `cameras`            | Data kamera, `rtsp_url_encrypted` (`bytea`), `approval_status`, `desired_on`, `schedule`, `zone_config`.                                 |
| `camera_models`      | Model terpilih per kamera, `price_snapshot`, dan `paid_until`.                                                                           |
| `detector_proposals` | Usulan penambahan detektor dari admin yang menunggu persetujuan user.                                                                    |
| `invoices`           | Tagihan langganan user (`status`, `dunning_stage`, `period_start`, `period_end`).                                                        |
| `invoice_items`      | Rincian item invoice per `camera_model_id` (siap flag `is_prorata`).                                                                     |
| `payments`           | Catatan transaksi pembayaran (`mock`, `manual`, `midtrans`, `xendit`).                                                                   |
| `workers`            | Registry GPU worker (`name`, `gpu_name`, `vram_total_mb`, `max_cameras`, `priority`, `status`).                                          |
| `camera_assignments` | Penempatan kamera $\leftrightarrow$ worker (unique parsial: maks 1 assignment aktif per kamera).                                         |
| `events`             | Rekaman alarm, bukti MinIO, `user_feedback`, serta validasi resmi `admin_ops`/`super_admin` (`verified_label`, `true_class`, `true_suspect_track_id`). |
| `audit_logs`         | Log audit permanen (_append-only_) untuk setiap aksi sensitif admin.                                                                     |

---

## 🔌 Daftar Endpoint Utama

> **Konvensi API Versioning:** `GET /health` berada di root (`/`), sedangkan seluruh endpoint REST dan WebSocket di bawah ini menggunakan prefix **`/api/v1`** (contoh: `/api/v1/auth/login`, `/api/v1/cameras`, `/api/v1/ws/alarms`).

<details>
<summary>Klik untuk melihat seluruh daftar endpoint REST & WebSocket (tersedia interaktif di <code>/docs</code>)</summary>

| Area                    | Endpoint                                                                                                                                            | Akses                                   |
| :---------------------- | :-------------------------------------------------------------------------------------------------------------------------------------------------- | :-------------------------------------- |
| **System**              | `GET /health`                                                                                                                                       | Publik                                  |
| **Auth**                | `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `POST /api/v1/auth/refresh`, `GET /api/v1/auth/me`                                                                     | Publik / Login                          |
| **Models**              | `GET /api/v1/models`                                                                                                                                       | Semua role login                        |
|                         | `GET /api/v1/admin/models`                                                                                                                                 | `super_admin`, `admin_ops`              |
|                         | `POST /api/v1/admin/models`, `PATCH /api/v1/admin/models/{id}`, `PATCH /api/v1/admin/models/{id}/thresholds`, `DELETE /api/v1/admin/models/{id}`                                | `super_admin`                           |
| **Cameras**             | `POST/GET /api/v1/cameras`, `GET/PATCH/DELETE /api/v1/cameras/{id}`, `PUT /api/v1/cameras/{id}/models`, `POST /api/v1/cameras/{id}/toggle`, `GET /api/v1/cameras/{id}/live-url`        | `user` (milik sendiri)                  |
|                         | `GET /api/v1/cameras/{id}/proposals`, `POST /api/v1/cameras/{id}/proposals/{pid}/respond`                                                                         | `user` (milik sendiri)                  |
|                         | `GET /api/v1/admin/cameras`, `POST /api/v1/admin/cameras/{id}/test`, `/approve`, `/reject`, `POST /api/v1/admin/cameras/{id}/proposals`                                  | `super_admin`, `admin_ops`              |
| **Billing**             | `POST /api/v1/billing/quote`, `POST /api/v1/billing/checkout`, `GET /api/v1/billing/invoices`, `GET /api/v1/billing/invoices/{id}`, `POST /api/v1/billing/invoices/{id}/mock-pay`      | `user`                                  |
|                         | `POST /api/v1/billing/webhook/{provider}`                                                                                                                  | Provider                                |
|                         | `GET /api/v1/admin/invoices`, `GET /api/v1/admin/customers`                                                                                                       | `super_admin`, `admin_ops`              |
|                         | `POST /api/v1/admin/invoices/{id}/manual-pay`                                                                                                              | `super_admin`                           |
| **Events & HITL**       | `GET /api/v1/events`, `GET /api/v1/events/{id}`, `PATCH /api/v1/events/{id}/feedback`, `WS /api/v1/ws/alarms?token=<JWT>`                                                       | `user` (milik sendiri)                  |
|                         | `GET /api/v1/admin/events`, `PATCH /api/v1/admin/events/{id}/verify`, `POST /api/v1/admin/events/bulk-verify`, `GET /api/v1/admin/events/export-csv`                            | `admin_ops`, `super_admin`              |
| **Workers & Scheduler** | `GET/POST /api/v1/admin/workers`, `PATCH /api/v1/admin/workers/{id}`, `GET /api/v1/admin/assignments`, `POST /api/v1/admin/scheduler/reconcile`, `GET /api/v1/admin/scheduler/waiting` | `super_admin`, `admin_ops`              |
| **Stats & Audit**       | `GET /api/v1/admin/stats`, `PATCH /api/v1/admin/customers/{id}/active`, `GET /api/v1/admin/audit-logs`                                                                   | `super_admin`, `admin_ops`              |

</details>

---

## ⚙️ Instalasi & Menjalankan di Lokal

### 1. Siapkan Virtual Environment & Dependensi

```powershell
cd "d:\semester_5\Satpamku Bengkod\be-satpamku"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### 2. Konfigurasi `.env` (Neon PostgreSQL + Kunci Rahasia)

```powershell
Copy-Item .env.example .env

# Generate JWT_SECRET_KEY & RTSP_ENCRYPTION_KEY lalu salin ke .env
.\.venv\Scripts\python.exe -c "import secrets; from cryptography.fernet import Fernet; print('JWT_SECRET_KEY=' + secrets.token_hex(32)); print('RTSP_ENCRYPTION_KEY=' + Fernet.generate_key().decode())"
```

Isi `DATABASE_URL` (URL **Pooled** `-pooler` Neon dengan awalan `postgresql+asyncpg://`) dan `DIRECT_DATABASE_URL` (URL **Direct** Neon dengan awalan `postgresql+psycopg://`) di dalam `.env`.

### 3. Jalankan Infra Docker, Migrasi Alembic & Seed Awal

```powershell
# 1. Nyalakan Redis, MinIO, dan MediaMTX
docker compose up -d
# (Gunakan `docker compose --profile local-db up -d` jika ingin memakai Postgres lokal tanpa Neon)

# 2. Jalankan migrasi tabel ke database Neon
.\.venv\Scripts\alembic.exe upgrade head

# 3. Buat akun super_admin pertama & isi 5 model deteksi awal
.\.venv\Scripts\python.exe -m tools.seed_admin --email admin@satpamku.id --name "Super Admin"
.\.venv\Scripts\python.exe -m tools.seed_models

# 4. Jalankan server FastAPI
.\.venv\Scripts\uvicorn.exe app.main:app --reload
```

Buka **http://127.0.0.1:8000/docs** untuk mencoba seluruh endpoint secara interaktif (login via `/api/v1/auth/login`, salin `access_token`, lalu klik **Authorize**).

---

## 🧪 Pengujian & Simulasi Distributed Computing (1 Laptop)

### 1. Menjalankan Automated Test Suite

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

Saat ini tersedia **16 pengujian otomatis** (`tests/test_fase0.py` – `tests/test_fase9_hardening.py`).

### 2. Simulasi Spillover, Failover & Scale-Down Tanpa GPU

1. Daftarkan 2 worker via `POST /api/v1/admin/workers`: `worker-b` (`priority: 1, max_cameras: 2`) dan `worker-c` (`priority: 2, max_cameras: 5`).
2. Buka 2 terminal baru di `be-satpamku` dan jalankan simulator:

   ```powershell
   # Terminal Worker B
   .\.venv\Scripts\python.exe -m tools.fake_worker --mode worker --worker-id <UUID_WORKER_B> --vram-total 4096

   # Terminal Worker C
   .\.venv\Scripts\python.exe -m tools.fake_worker --mode worker --worker-id <UUID_WORKER_C> --vram-total 8192
   ```

3. Tambahkan, _approve_, dan bayar (`mock-pay`) 3 kamera di `/docs`:
   - **Spillover:** 2 kamera pertama masuk ke `worker-b`, kamera ke-3 otomatis dialihkan ke `worker-c`.
   - **Failover:** Tekan `Ctrl+C` di Terminal Worker B $\rightarrow$ setelah TTL 15 detik habis, kedua kameranya otomatis pindah ke `worker-c`.
   - **Scale-Down:** Matikan kamera (`POST /api/v1/cameras/{id}/toggle` `desired_on=false`) $\rightarrow$ `worker-c` kembali ke status `idle`.
4. Untuk simulasi alarm dari worker ke Redis $\rightarrow$ Neon $\rightarrow$ MinIO $\rightarrow$ WebSocket:
   ```powershell
   .\.venv\Scripts\python.exe -m tools.fake_worker --mode alarm --camera-id <UUID_KAMERA> --cls Burglary --score 0.92
   ```
