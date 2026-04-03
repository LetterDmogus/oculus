# OculUS Operator Manual (Strict)

Dokumen ini adalah sumber kebenaran untuk penggunaan tool `oculus`.
Jalankan `oculus help` untuk menampilkan file ini.

## 1) Prinsip Wajib
- Gunakan **batch steps** untuk task multi-langkah agar state browser tetap konsisten.
- Jangan spam screenshot setiap langkah; ambil screenshot hanya saat ada state/layout berubah.
- Selalu validasi hasil dengan `get_page_info` setelah aksi penting (login, submit, navigasi).
- Jika action klik/form berpotensi redirect, gunakan wait yang cukup (`maps_and_wait`, `wait_for network_idle`).
- Satu sesi server = satu konteks browser. Cookie/session akan tetap selama server belum shutdown.
- Default targeting aksi adalah **visible-only**. Untuk hidden element, set `include_hidden=true` secara eksplisit.
- Gunakan `scope_selector` untuk membatasi target di container spesifik (hindari salah klik elemen mobile/hidden).

## 2) Manajemen Path Screenshot (Ketat)
- Wajib pakai path absolut.
- Direkomendasikan simpan di folder sesi:
  - `/tmp/oculus/<run_id>/`
- Penamaan file wajib berurutan:
  - `01_login_before.png`
  - `02_login_after.png`
  - `03_dashboard.png`
- Jangan overwrite file yang sama di langkah berbeda.
- Untuk bukti final, selalu simpan minimal:
  - 1 screenshot sebelum aksi utama
  - 1 screenshot setelah aksi utama
- Catatan: file di `/tmp` bisa hilang setelah reboot/cleanup OS.

## 3) Kapan Pakai Screenshot
- `capture_annotated_screenshot`:
  - Saat perlu identifikasi elemen berbasis `visual_id`.
  - Saat analisis layout/klik berbasis visi.
- `capture_full_page_screenshot`:
  - Saat butuh bukti UI akhir per halaman.
- Hindari screenshot beruntun tanpa ada perubahan UI.
- `visual_id` hanya valid untuk snapshot halaman saat ini. Setelah navigasi/layout berubah, recapture.

## 4) Urutan Kerja yang Direkomendasikan
1. `maps_and_wait` ke URL target.
2. `capture_annotated_screenshot` (opsional, hanya jika perlu visual targeting).
3. Interaksi (`click_by_text`, `click_by_visual_id`, `fill_form_and_submit`, dll).
4. `wait_for` jika halaman butuh settle tambahan.
5. `get_page_info` untuk validasi URL/title/ready state.
6. `capture_full_page_screenshot` untuk output final.
7. `get_browser_console_logs` dan `get_failed_network_requests` untuk debug jika hasil tidak sesuai.

## 5) Aturan Anti-Spam untuk Agent
- Maksimal 1 screenshot per state kritikal.
- Maksimal 1 pemanggilan list/inspect DOM besar per state.
- Jika aksi gagal, jangan ulang >2 kali dengan parameter sama.
- Setelah dua gagal beruntun:
  - Ambil `get_page_info`
  - Ambil `extract_flash_messages`
  - Ambil `get_browser_console_logs`
  - Ambil `get_failed_network_requests`
  - Baru ubah strategi.

## 5.1) Assertion Bawaan
- Gunakan `assert_state` untuk validasi cepat:
  - URL aktif (`url_contains`, `url_equals`, `url_regex`)
  - Menu/tab aktif (`active_selector`, `active_class`)
  - Elemen wajib ada/tidak ada/visible/hidden

## 6) Template JSON Batch (Disarankan)
```json
{
  "id": 100,
  "tool": "batch",
  "args": {
    "continue_on_error": true,
    "steps": [
      {"tool":"maps_and_wait","args":{"url":"http://localhost:8000/login"}},
      {"tool":"fill_form_and_submit","args":{
        "fields":[
          {"selector":"input[type='email']","value":"admin@bees.id"},
          {"selector":"input[type='password']","value":"password"}
        ],
        "submit_selector":"button[type='submit']",
        "wait_for_network_idle":true,
        "network_idle_timeout_ms":15000
      }},
      {"tool":"get_page_info","args":{}},
      {"tool":"capture_full_page_screenshot","args":{"path":"/tmp/oculus/run-001/03_dashboard.png"}}
    ]
  }
}
```

## 7) Protokol Hasil yang Harus Dicek Agent
- `ok: true` bukan jaminan outcome bisnis sukses.
- Wajib cek:
  - `data.final_url`
  - `data.title`
  - indikator visual/screenshot final
- Untuk login:
  - sukses jika URL/page info menunjukkan dashboard (atau halaman pasca-login yang diharapkan).

## 8) Shutdown & Kebersihan Sesi
- Gunakan `shutdown` setelah task selesai (untuk server mode).
- Simpan artefak screenshot yang penting, hapus yang noise.
- Jangan biarkan sesi headed terbuka tanpa kebutuhan.
- Untuk QA regression, gunakan `generate_report` di akhir batch.

## 9) Perintah Cepat
- Lihat manual ini:
  - `oculus help`
- Lihat lokasi file manual:
  - `oculus help --path-only`
- Lihat daftar semua tool:
  - `oculus tools`
  - `oculus tools --path-only`
