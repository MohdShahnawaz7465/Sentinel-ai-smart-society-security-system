# Contributing to Sentinel AI

Thank you for helping improve Sentinel AI!

## Local Verification
```powershell
.\venv\Scripts\python.exe -m database.create_database
.\venv\Scripts\python.exe -m database.society_db
.\venv\Scripts\python.exe final_project_audit.py
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Guidelines
- Preserve **multi-society data isolation**: every database read/write must go through `society_session` / scoped helpers.
- Never commit local `*.db` files, `.env` secrets, face images (`dataset/`), trained galleries (`trainer1/`), or ONNX model weights (`models/`).
- Keep PRs focused and include unit tests under `tests/`.
