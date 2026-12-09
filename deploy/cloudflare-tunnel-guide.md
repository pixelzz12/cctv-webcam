# Cloudflare Tunnel + Cloudflare Access (Zero Trust Email OTP) Guide

Panduan ini menghubungkan **NOVA Sentinel** (`http://127.0.0.1:8090` di server/LXC) ke domain publik **`https://cam.yourdomain.com`** tanpa membuka satu pun port di router rumah (Zero Port-Forwarding).

---

## 1. Pasang & Konfigurasi Cloudflare Tunnel (`cloudflared`)

Di dalam LXC / server Debian:

```bash
curl -L --output cloudflared.deb https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb
sudo dpkg -i cloudflared.deb
rm cloudflared.deb
```

Buka **Cloudflare Zero Trust Dashboard** → **Networks** → **Tunnels**:
1. Pilih tunnel existing kamu (atau buat tunnel baru, misal `nova-sentinel`).
2. Masuk ke tab **Public Hostname** → klik **Add a public hostname**:
   - **Subdomain:** `cam`
   - **Domain:** `yourdomain.com`
   - **Service Type:** `HTTP`
   - **URL:** `127.0.0.1:8090` (atau `<LXC_LAN_IP>:8090`)
3. Simpan. Sekarang `https://cam.yourdomain.com` terhubung ke NOVA Sentinel.

---

## 2. Aktifkan Cloudflare Access (Zero Trust Email OTP Gate)

Agar orang lain **bahkan tidak bisa melihat halaman login NOVA Sentinel**:

1. Buka **Cloudflare Zero Trust Dashboard** → **Access** → **Applications** → **Add an application**.
2. Pilih **Self-hosted**.
3. Isi konfigurasi:
   - **Application name:** `NOVA Sentinel CCTV`
   - **Session Duration:** `24 hours`
   - **Application domain:** `cam.yourdomain.com`
4. Pada bagian **Policies** → buat policy baru:
   - **Policy name:** `Allow Owner Only`
   - **Action:** `Allow`
   - **Include rule:** `Emails` → masukkan email pribadi pemilik (`you@example.com`).
5. Pastikan **One-time PIN** aktif di **Settings → Authentication → Login methods**.
6. Simpan aplikasi.

---

## 3. Set Cookie Secure di Produksi

Di file `.env` pada server produksi, pastikan opsi berikut diaktifkan karena akses publik berjalan lewat HTTPS Cloudflare:

```ini
SENTINEL_COOKIE_SECURE=true
```

## 4. Verifikasi Keamanan

- Coba buka `https://cam.yourdomain.com` dari mode Incognito / HP dengan jaringan seluler (4G/5G):
  1. **Lapis 1:** Cloudflare Access akan meminta Email OTP.
  2. **Lapis 2:** Setelah lolos OTP, halaman login PIN/Password NOVA Sentinel muncul.
  3. **Lapis 3:** Endpoint `/api/stream/mjpeg`, `/ws/telemetry`, dan `/api/media/*` menolak semua akses tanpa session cookie atau `X-API-Key` yang valid (`HTTP 401`).
