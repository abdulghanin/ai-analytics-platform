Load test helper

Run the synthetic load test to upload many small Excel files to the local backend.

Requirements:
- Python 3.11
- aiohttp, pandas

Install requirements (preferably inside `backend/venv`):

```powershell
.\backend\venv\Scripts\Activate.ps1
python -m pip install aiohttp pandas openpyxl
```

Run the test (example):

```powershell
python scripts/load_test.py --count 60 --concurrency 4 --backend http://127.0.0.1:8000 --token "<JWT>"
```

Results are written to `scripts/load_test_results.csv` and sample files are created under `scripts/load_test_samples`.
