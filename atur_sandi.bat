@echo off
rem Atur atau ganti kata sandi operator dashboard (hanya hash-nya yang disimpan di config\config.yaml).
cd /d "%~dp0"
venv\Scripts\python.exe -c "import yaml" >nul 2>&1 || (
    echo Lingkungan Python belum siap di laptop ini. Jalankan setup.bat dulu.
    pause
    exit /b 1
)
venv\Scripts\python.exe scripts\atur_sandi.py
pause
