"""
Atur atau ganti kata sandi operator dashboard.

Kata sandi diketik tanpa tampil di layar. Yang disimpan hanya hash PBKDF2-HMAC-SHA256 dengan salt acak, di
config/config.yaml bagian `auth`. File itu tidak ikut diunggah ke repositori (.gitignore).
Jalankan ulang run.bat setelah mengganti kata sandi.

Cara pakai (dari folder proyek):
  venv\\Scripts\\python.exe scripts\\atur_sandi.py
  venv\\Scripts\\python.exe scripts\\atur_sandi.py --username operator
"""

import argparse
import getpass
import os
import re
import shutil
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from src.config import CONFIG_PATH  # noqa: E402
from src.web.auth import hash_password  # noqa: E402

PANJANG_MIN = 8


def simpan_hash(path: str, username: str, password_hash: str) -> None:
    """Tulis bagian `auth` ke config.yaml tanpa menghapus komentar dan pengaturan lain."""
    if not os.path.exists(path):
        contoh = os.path.join(os.path.dirname(path), "config.example.yaml")
        if os.path.exists(contoh):
            shutil.copyfile(contoh, path)
        else:
            open(path, "w", encoding="utf-8").close()
    with open(path, "r", encoding="utf-8") as f:
        teks = f.read()

    blok = f'auth:\n  operator_username: "{username}"\n  operator_password_hash: "{password_hash}"\n'
    pola = re.compile(r"^auth:\n(?:[ \t]+.*\n?|[ \t]*\n)*", re.M)
    if pola.search(teks):
        teks = pola.sub(lambda _: blok, teks, count=1)
    else:
        teks = teks.rstrip("\n") + "\n\n" + blok
    with open(path, "w", encoding="utf-8") as f:
        f.write(teks)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--username", default="operator", help="nama pengguna operator (bawaan: operator)")
    args = parser.parse_args()

    sandi = getpass.getpass(f"Kata sandi baru untuk '{args.username}' (minimal {PANJANG_MIN} karakter): ")
    if len(sandi) < PANJANG_MIN:
        sys.exit(f"Kata sandi terlalu pendek (minimal {PANJANG_MIN} karakter). Tidak ada yang diubah.")
    if getpass.getpass("Ketik ulang kata sandi: ") != sandi:
        sys.exit("Kedua kata sandi tidak sama. Tidak ada yang diubah.")

    simpan_hash(CONFIG_PATH, args.username, hash_password(sandi))
    print(f"Hash kata sandi tersimpan di {CONFIG_PATH}.")
    print("Jalankan ulang run.bat agar kata sandi baru berlaku.")


if __name__ == "__main__":
    main()
