# Panduan Deployment & Koneksi 3 Laptop — Satpamku

## 1. Main Server A (Lenovo Yoga)

### Mode Development Lokal (Uvicorn langsung)
```powershell
docker compose up -d
.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000 --reload
```

### Mode Container Penuh (Docker Yoga / VPS)
```powershell
docker compose --profile app up -d --build
```
Container `satpamku-be` sudah menyertakan `ffmpeg`/`ffprobe` untuk endpoint tes koneksi kamera (`POST /admin/cameras/{id}/test`) dan otomatis terhubung ke **Neon PostgreSQL** via `.env`.

### Akses Eksternal dari FE Vercel (Opsional via Cloudflare Tunnel)
Jika Frontend (React + Vite) di-deploy di Vercel dan perlu mengakses API FastAPI atau WebRTC MediaMTX di Lenovo Yoga:
1. Pasang `cloudflared` di Lenovo Yoga.
2. Jalankan tunnel ke port FastAPI:
   ```powershell
   cloudflared tunnel --url http://localhost:8000
   ```
3. Tambahkan domain `https://...` tersebut ke `CORS_ORIGINS` di `.env` (dipisah koma dengan `http://localhost:5173`).

---

## 2. Menghubungkan Worker B (IdeaPad) & Worker C (Legion) di LAN

Pastikan ketiga laptop berada di jaringan LAN/Wi-Fi yang sama, lalu cek IP Lenovo Yoga (misal `192.168.1.100`).

Di **IdeaPad (`worker-b`)** dan **Legion (`worker-c`)**:
1. Pastikan port `6379` (Redis), `9000` (MinIO), dan `8554` (MediaMTX) di Firewall Windows Yoga diizinkan untuk jaringan Private.
2. Atur environment variable sebelum menjalankan worker:
   ```powershell
   $env:REDIS_URL = "redis://192.168.1.100:6379/0"
   $env:MINIO_ENDPOINT = "192.168.1.100:9000"
   $env:MEDIAMTX_RTSP_URL = "rtsp://192.168.1.100:8554"
   ```
3. Jalankan worker dengan UUID masing-masing (dari `GET /admin/workers`).

---

## 3. Catatan Produksi (VPS + Neon + Payment Gateway)
- Gunakan `DIRECT_DATABASE_URL` untuk menjalankan `alembic upgrade head` saat deploy rilis baru, dan `DATABASE_URL` (`-pooler`) untuk trafik aplikasi FastAPI.
- Ubah `ALLOW_PRIVATE_RTSP_TEST=false` di `.env` produksi agar proteksi SSRF aktif penuh.
- Ubah `PAYMENT_PROVIDER=midtrans` (atau `xendit`) saat mengaktifkan webhook pembayaran nyata di `/billing/webhook/{provider}`.
