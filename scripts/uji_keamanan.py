"""
Uji keamanan akses operator (black-box) terhadap aplikasi web dashboard.

Setiap skenario mengirim permintaan HTTP ke aplikasi FastAPI yang sama dengan dashboard
(lewat TestClient, tanpa membuka kamera), lalu membandingkan respons dengan yang diharapkan.
Kata sandi yang dipakai adalah kata sandi uji acak sementara; config/config.yaml tidak diubah.

Cara pakai (dari folder proyek):
  venv\\Scripts\\python.exe scripts\\uji_keamanan.py
  venv\\Scripts\\python.exe scripts\\uji_keamanan.py --simpan hasil_uji_keamanan.txt
"""

import argparse
import datetime
import os
import platform
import re
import secrets
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from fastapi.testclient import TestClient  # noqa: E402

from src.config import load_config  # noqa: E402
from src.web import auth  # noqa: E402
from src.web.app import app  # noqa: E402

USERNAME = "operator"
API_OPERATOR = [  # (metode, path, body JSON)
    ("POST", "/api/settings", {"sensitivity": 30}),
    ("POST", "/api/reference", None),
    ("POST", "/api/recording", None),
    ("POST", "/api/ptz/reset", None),
]


def klien():
    # Tanpa blok `with`: lifespan (kamera, detektor) tidak dijalankan.
    return TestClient(app, follow_redirects=False)


def login(c, password):
    return c.post("/login", data={"username": USERNAME, "password": password})


def ke_login(r):
    return r.status_code == 303 and r.headers.get("location", "").startswith("/login")


def kasus_halaman_tanpa_login():
    r = klien().get("/operator")
    return ke_login(r), f"HTTP {r.status_code}, dialihkan ke {r.headers.get('location')}"


def kasus_api_tanpa_login():
    c = klien()
    kode = []
    for metode, path, body in API_OPERATOR:
        r = c.request(metode, path, json=body)
        kode.append((path, r.status_code))
    ok = all(k == 401 for _, k in kode)
    return ok, "; ".join(f"{p} → HTTP {k}" for p, k in kode)


def kasus_sandi_salah(password):
    c = klien()
    r = login(c, password + "x")
    ok = ke_login(r) and "error=" in r.headers.get("location", "") and "session_token" not in r.cookies
    r2 = c.get("/operator")
    ok = ok and ke_login(r2)
    return ok, f"HTTP {r.status_code}, tanpa cookie sesi; halaman operator tetap dialihkan ke /login"


def kasus_pengguna_tidak_dikenal(password):
    c = klien()
    r = c.post("/login", data={"username": "admin", "password": password})
    ok = ke_login(r) and "session_token" not in r.cookies
    return ok, f"HTTP {r.status_code}, dialihkan ke /login dengan pesan galat"


def kasus_sandi_benar(password):
    c = klien()
    r = login(c, password)
    cookie = r.headers.get("set-cookie", "")
    r2 = c.get("/operator")
    max_age = re.search(r"Max-Age=(\d+)", cookie, re.I)
    ok = (r.status_code == 303 and r.headers.get("location") == "/operator" and "httponly" in cookie.lower()
          and r2.status_code == 200)
    return ok, (f"HTTP {r.status_code} ke /operator, cookie HttpOnly berlaku "
                f"{int(max_age.group(1)) // 3600 if max_age else '?'} jam; halaman operator HTTP {r2.status_code}")


def kasus_api_dengan_login(password):
    c = klien()
    login(c, password)
    r = c.post("/api/settings", json={"sensitivity": 30})
    return r.status_code == 200, f"/api/settings → HTTP {r.status_code}"


def kasus_sesi_kedaluwarsa(password):
    c = klien()
    login(c, password)
    token = c.cookies.get("session_token")
    auth._sessions[token]["created_at"] -= auth.SESSION_DURATION + 1   # majukan waktu 8 jam + 1 detik
    r = c.get("/operator")
    return ke_login(r) and token not in auth._sessions, f"HTTP {r.status_code}, dialihkan ke /login; sesi dihapus"


def kasus_logout(password):
    c = klien()
    login(c, password)
    token = c.cookies.get("session_token")
    c.get("/logout")
    c.cookies.set("session_token", token)   # coba pakai lagi token lama
    r = c.get("/operator")
    return ke_login(r), f"token lama ditolak: HTTP {r.status_code}, dialihkan ke /login"


def kasus_penyimpanan_sandi():
    # kata sandi tertulis di kode = teks literal yang langsung di-hash, atau hash yang sudah terisi di contoh konfigurasi
    temuan = []
    literal_di_hash = re.compile(r"""["'][^"'\n]+["']\s*\.encode\(""")
    with open(os.path.join(PROJECT_ROOT, "src", "web", "auth.py"), encoding="utf-8") as fh:
        if literal_di_hash.search(fh.read()):
            temuan.append("src/web/auth.py")
    with open(os.path.join(PROJECT_ROOT, "config", "config.example.yaml"), encoding="utf-8") as fh:
        if re.search(r"""operator_password_hash:\s*["']?[^"'\s#]+""", fh.read()):
            temuan.append("config/config.example.yaml")
    if temuan:
        return False, "kata sandi masih tertulis di: " + ", ".join(temuan)

    # hash ber-salt: kata sandi yang sama menghasilkan hash berbeda, tetapi keduanya tetap terverifikasi
    contoh = secrets.token_urlsafe(10)
    h1, h2 = auth.hash_password(contoh), auth.hash_password(contoh)
    iterasi, salt, _ = auth.parse_hash(h1)
    if h1 == h2 or not (auth.verify_password(contoh, h1) and auth.verify_password(contoh, h2)):
        return False, "hash tidak memakai salt acak atau verifikasi gagal"
    if iterasi < 10_000:
        return False, f"iterasi PBKDF2 terlalu kecil ({iterasi})"
    iterasi_teks = f"{iterasi:,}".replace(",", ".")
    skema = f"hash PBKDF2-HMAC-SHA256, salt acak {len(salt)} byte, {iterasi_teks} iterasi"

    tersimpan = str(load_config()["auth"].get("operator_password_hash") or "").strip()
    if not tersimpan:
        isi = "hash di config.yaml belum diatur (jalankan atur_sandi.bat)"
    elif auth.parse_hash(tersimpan) is not None:
        isi = "config.yaml hanya berisi hash PBKDF2"
    else:
        return False, "isi operator_password_hash di config.yaml bukan hash PBKDF2"
    return True, f"tidak ada kata sandi tertulis di kode sumber; {skema}; {isi}"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--simpan", help="simpan hasil ke file teks")
    args = parser.parse_args()

    password = secrets.token_urlsafe(12)   # kata sandi uji sementara, tidak disimpan
    auth.OPERATORS.clear()
    auth.OPERATORS[USERNAME] = {"password_hash": auth.hash_password(password), "nama": "Operator Uji"}

    kasus = [
        ("Membuka halaman operator tanpa login", "Dialihkan ke halaman login", kasus_halaman_tanpa_login),
        ("Memanggil fungsi pengendalian tanpa login (pengaturan, referensi, rekam, PTZ)", "Ditolak (HTTP 401)",
         kasus_api_tanpa_login),
        ("Login dengan kata sandi salah", "Login ditolak", lambda: kasus_sandi_salah(password)),
        ("Login dengan nama pengguna tidak dikenal", "Login ditolak", lambda: kasus_pengguna_tidak_dikenal(password)),
        ("Login dengan kata sandi benar", "Halaman operator terbuka", lambda: kasus_sandi_benar(password)),
        ("Memanggil fungsi pengendalian setelah login", "Diterima (HTTP 200)", lambda: kasus_api_dengan_login(password)),
        ("Mengakses kembali setelah sesi 8 jam berakhir", "Diminta login ulang", lambda: kasus_sesi_kedaluwarsa(password)),
        ("Memakai token sesi lama setelah logout", "Ditolak, diminta login ulang", lambda: kasus_logout(password)),
        ("Memeriksa penyimpanan kata sandi", "Kata sandi tidak tertulis dalam bentuk asli", kasus_penyimpanan_sandi),
    ]
    baris = [
        "Uji keamanan akses operator (black-box)",
        f"Waktu      : {datetime.datetime.now():%d-%m-%Y %H.%M.%S}",
        f"Perangkat  : {platform.node()}, {platform.processor() or platform.machine()}, {platform.system()} {platform.release()}",
        f"Python     : {platform.python_version()}",
        "",
    ]
    sesuai = 0
    for no, (skenario, harapan, fn) in enumerate(kasus, 1):
        ok, ket = fn()
        sesuai += ok
        baris += [f"{no}. {skenario}", f"   Diharapkan : {harapan}",
                  f"   Hasil      : {'SESUAI' if ok else 'TIDAK SESUAI'} - {ket}", ""]
    baris.append(f"Sesuai: {sesuai} dari {len(kasus)} skenario")
    teks = "\n".join(baris)
    print(teks)
    if args.simpan:
        with open(args.simpan, "w", encoding="utf-8") as f:
            f.write(teks + "\n")


if __name__ == "__main__":
    main()
