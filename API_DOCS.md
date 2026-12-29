# Special Days Calendar API Documentation

REST API berbasis **FastAPI + PostgreSQL** untuk mengelola **hari libur (`holiday`), cuti bersama (`cuti_bersama`), dan hari spesial lainnya** melalui JSON (untuk aplikasi mobile) serta **upload & download CSV** untuk manajemen data secara massal.

*(Perhitungan tanggal & hari default sudah ditangani secara offline di front-end mobile.)*

## Import ke Postman / Insomnia / Swagger
- **Postman Collection:** [`postman_collection.json`](./postman_collection.json)
- **OpenAPI 3.1 JSON:** [`openapi.json`](./openapi.json)
- **Swagger UI Live:** `http://43.173.32.110:8000/docs`

---

## Format CSV

Header kolom CSV:
```csv
id,date,name,category,description,is_national
```

| Kolom | Wajib | Keterangan |
| :--- | :---: | :--- |
| `id` | Tidak | Kosongkan untuk data baru. Saat download dari database, `id` otomatis terisi agar proses edit + re-upload mengupdate baris yang sama. |
| `date` | **Ya** | Format `YYYY-MM-DD`, contoh `2026-03-20` |
| `name` | **Ya** | Nama hari spesial, contoh `Cuti Bersama Idul Fitri` |
| `category` | Tidak | Default `other`. Contoh: `holiday`, `cuti_bersama`, `religious`, `company`, `other` |
| `description` | Tidak | Catatan tambahan |
| `is_national` | Tidak | `true`/`false` (mendukung `1/0`, `ya/tidak`). Default `true` untuk `holiday` & `cuti_bersama`, `false` untuk lainnya. |

> Mendukung separator koma (`,`) maupun titik-koma (`;` dari Excel lokal Indonesia) dan UTF-8 BOM.

---

## Alur Edit Data via CSV (Download → Edit → Upload)

1. **Download data existing dari PostgreSQL:**
   `GET /special-days/download-csv` (atau `GET /special-days/download-csv?year=2026`)
2. **Edit di Excel / Google Sheets:**
   - Ubah nama/tanggal/kategori baris yang ada (biarkan kolom `id` tetap ada).
   - Tambahkan baris baru dengan kolom `id` dikosongkan.
3. **Upload kembali ke server:**
   - **Tambah / Update saja (aman, tidak menghapus baris lain):**
     `POST /special-days/upload-csv?mode=upsert`
   - **Sinkron penuh (termasuk jika ada baris yang Anda hapus di CSV):**
     `POST /special-days/upload-csv?mode=replace&year=2026` *(atau tanpa `year` untuk replace seluruh tabel)*

---

## Endpoints

| Method | Path | Fungsi |
| :--- | :--- | :--- |
| `GET` | `/` | Health check API & status koneksi PostgreSQL |
| `GET` | `/special-days` | Ambil daftar hari spesial dalam JSON (filter: `year`, `month`, `category`, `is_national`, `start_date`, `end_date`, `search`) |
| `GET` | `/special-days/categories` | Daftar kategori yang ada beserta jumlah datanya |
| `GET` | `/special-days/template-csv` | Download contoh template CSV |
| `GET` | `/special-days/download-csv` | Download data existing dari PostgreSQL dalam format CSV (filter: `year`, `month`, `category`, `is_national`) |
| `POST` | `/special-days/upload-csv` | Upload file `.csv` (`form-data` field `file`), query `mode=upsert\|replace` dan opsional `year` |
| `GET` | `/special-days/{id}` | Detail 1 hari spesial |
| `POST` | `/special-days` | Tambah 1 hari spesial via JSON |
| `PUT` | `/special-days/{id}` | Edit 1 hari spesial via JSON |
| `DELETE` | `/special-days/{id}` | Hapus 1 hari spesial |

---

## Contoh Response JSON untuk Mobile (`GET /special-days?year=2026`)

```json
{
  "total": 2,
  "items": [
    {
      "id": 1,
      "date": "2026-01-01",
      "name": "Tahun Baru 2026 Masehi",
      "category": "holiday",
      "description": "Hari Libur Nasional",
      "is_national": true,
      "created_at": "2026-12-29T08:00:00+07:00",
      "updated_at": "2026-12-29T08:00:00+07:00"
    },
    {
      "id": 2,
      "date": "2026-03-20",
      "name": "Cuti Bersama Idul Fitri",
      "category": "cuti_bersama",
      "description": "SKB 3 Menteri",
      "is_national": true,
      "created_at": "2026-12-29T08:00:00+07:00",
      "updated_at": "2026-12-29T08:00:00+07:00"
    }
  ]
}
```
