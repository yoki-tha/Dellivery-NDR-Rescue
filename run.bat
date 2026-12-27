@echo off
python -m pip install -r requirements.txt
python -m uvicorn server:app --port 8000
pause
