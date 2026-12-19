@echo off
if not exist venv (
    echo Membuat virtual environment...
    python -m venv venv
    call venv\Scripts\activate
    echo Menginstall library dari requirements.txt...
    pip install -r requirements.txt
) else (
    call venv\Scripts\activate
)
echo Menjalankan Zera Tools...
start http://127.0.0.1:8000
python -m uvicorn server:app --host 127.0.0.1 --port 8000
pause
