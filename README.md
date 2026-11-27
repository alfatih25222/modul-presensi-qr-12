# Modul Presensi (QR Code) - Minggu 12

Implementasi sistem presensi berbasis QR code menggunakan FastAPI, SQLAlchemy (SQLite), PyJWT, qrcode, pandas/openpyxl, dan AI Attendance Insights.

## Fitur Utama
- QR Generation Service: Generate QR code unik per sesi kuliah (GET /attendance/qr/{schedule_id}) dengan token JWT (HS256), jti unik, dan masa berlaku 15 menit.
- Attendance Recording & Validation: Endpoint POST /attendance/scan memvalidasi token JWT & kedaluwarsa, jadwal kuliah hari ini, status enrollment mahasiswa di MK, cegah duplikat scan, serta menentukan status hadir (<=15 menit) atau terlambat (15-30 menit).
- Attendance Report & Excel Export: Endpoint GET /attendance/report/{course_id} untuk rekap persentase kehadiran dan daftar peringatan <75%, serta GET /attendance/report/{course_id}/export untuk export ke file .xlsx.
- AI Attendance Insights: Endpoint POST /attendance/ai-insights untuk menganalisis pola kehadiran, mendeteksi hari/jam dengan absent rate tinggi, serta menghasilkan insights dan actions terstruktur.
- Security: Validasi expiration token dan rate limiting untuk mencegah spam scan.

## Menjalankan Aplikasi & Testing
1. Aktifkan virtual environment `.venv` terlebih dahulu, lalu jalankan unit test: `python -m pytest -v`
2. Jalankan server: `uvicorn app.main:app --reload`
3. Buka dokumentasi interaktif di [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

Catatan: jika muncul file `test_geo.db` setelah menjalankan `pytest`, hapus file tersebut sebelum mengemas atau mengunggah tugas.