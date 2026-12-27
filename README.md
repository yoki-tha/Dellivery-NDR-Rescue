# Dellivery NDR rescue
## Windows setup
1. Install Python 3.10+ and tick "Add to PATH".
2. Extract the zip, open the folder, double-click run.bat.
3. Desk: http://localhost:8000, API docs: http://localhost:8000/docs
4. Settings are environment variables (see .env.example, not auto-loaded). In a terminal: `set SECRET_KEY=long-random-text`, then `run.bat`.
Troubleshooting: "python not found" means reinstall with PATH ticked; a busy port means change 8000 in run.bat.

## Settings
SECRET_KEY stores TMS keys encrypted (without it they are lost on restart). DESK_PASSWORD protects the desk (any username). TMS_API_KEY and AUTO_POLL=1 poll every minute. REMINDER_MINUTES defaults to 30.

## API
POST /api/eval/conversations {awb, tms_api_key}; POST /api/eval/conversations/{id}/messages {text}; POST /api/sync; GET /health.
Deploy: `uvicorn server:app --host 0.0.0.0 --port $PORT`

## Tests
`pip install pytest httpx` then `pytest -s`. TMS is faked inside tests only; the running app has no mock mode.

## Feature status and limits
Built: eval endpoints, TMS writes, polling, one reminder, encrypted keys, dashboard, takeover.
Limits: no LLM; no real chat channel (messages appear in the app); not tested against the live sandbox; pincode response format unverified; a failed write goes to the desk and is not retried (opt-out is); one instance only; a temporary host disk loses the database.
Test logins: desk password is DESK_PASSWORD.
The data folder holds organiser data and is git-ignored.

## AI usage log
Code and documents drafted by Claude; tests run by Claude. The running app calls no AI.
