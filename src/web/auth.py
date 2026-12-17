"""
Modul Autentikasi sederhana untuk EWS Banjir.
Menggunakan session cookie untuk membedakan Publik vs Operator.

Kata sandi operator tidak ditulis di kode. Yang disimpan hanya hash PBKDF2-HMAC-SHA256 dengan salt acak,
di config/config.yaml (bagian `auth`), dan file itu tidak ikut diunggah ke repositori.
Format hash: pbkdf2_sha256$<iterasi>$<salt hex>$<hash hex>.
Atur atau ganti kata sandi dengan atur_sandi.bat.
"""

import hashlib
import hmac
import secrets
import time

from src.config import load_config

SKEMA = "pbkdf2_sha256"
ITERASI = 600_000      # jauh di atas batas minimal 10.000 iterasi pada NIST SP 800-63B
PANJANG_SALT = 16      # byte


def hash_password(password: str, salt: bytes | None = None, iterations: int = ITERASI) -> str:
    """Hash kata sandi dengan PBKDF2-HMAC-SHA256; salt acak baru bila tidak diberikan."""
    salt = salt if salt is not None else secrets.token_bytes(PANJANG_SALT)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"{SKEMA}${iterations}${salt.hex()}${dk.hex()}"


def parse_hash(stored: str) -> tuple[int, bytes, bytes] | None:
    """Pecah hash tersimpan menjadi (iterasi, salt, hash); None bila formatnya bukan PBKDF2 yang dikenal."""
    try:
        skema, iterasi, salt_hex, dk_hex = stored.split("$")
        if skema != SKEMA:
            return None
        return int(iterasi), bytes.fromhex(salt_hex), bytes.fromhex(dk_hex)
    except ValueError:
        return None


def verify_password(password: str, stored: str) -> bool:
    parts = parse_hash(stored)
    if parts is None:
        return False
    iterasi, salt, dk = parts
    kandidat = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterasi)
    return hmac.compare_digest(kandidat, dk)


def _load_operators() -> dict:
    cfg = load_config()["auth"]
    password_hash = str(cfg.get("operator_password_hash") or "").strip()
    if not password_hash:
        print("[auth] Kata sandi operator belum diatur. Jalankan atur_sandi.bat; "
              "sampai saat itu halaman operator tidak bisa dibuka.")
        return {}
    if parse_hash(password_hash) is None:
        print("[auth] operator_password_hash di config.yaml bukan hash PBKDF2 yang dikenal. "
              "Jalankan ulang atur_sandi.bat; sampai saat itu halaman operator tidak bisa dibuka.")
        return {}
    return {
        str(cfg.get("operator_username") or "operator"): {
            "password_hash": password_hash,
            "nama": "Operator EWS",
        }
    }


OPERATORS = _load_operators()
_HASH_TIRUAN = hash_password(secrets.token_urlsafe(16))

# Penyimpanan session in-memory (reset saat server restart)
_sessions: dict[str, dict] = {}

# Durasi session: 8 jam
SESSION_DURATION = 8 * 3600


def authenticate(username: str, password: str) -> str | None:

    user = OPERATORS.get(username)
    if not user:
        verify_password(password, _HASH_TIRUAN)   # waktu respons sama dengan nama pengguna yang dikenal
        return None

    if not verify_password(password, user["password_hash"]):
        return None

    # Buat session token
    token = secrets.token_hex(32)
    _sessions[token] = {
        "username": username,
        "nama": user["nama"],
        "created_at": time.time()
    }
    return token


def validate_session(token: str) -> dict | None:
    """
    Validasi session token.
    Mengembalikan info user jika valid, None jika expired/tidak ada.
    """
    if not token:
        return None

    session = _sessions.get(token)
    if not session:
        return None

    # Cek apakah sudah expired
    if time.time() - session["created_at"] > SESSION_DURATION:
        _sessions.pop(token, None)
        return None

    return session


def logout(token: str):
    """Hapus session."""
    _sessions.pop(token, None)
