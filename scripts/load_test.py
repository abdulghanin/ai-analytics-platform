"""
Synthetic load test for document uploads.

Generates N small Arabic Excel files and uploads them concurrently to the backend
upload endpoint. Measures per-upload latency and overall throughput and writes
results to `scripts/load_test_results.csv`.

Usage:
  python scripts/load_test.py --count 60 --concurrency 4 --backend http://127.0.0.1:8000 --token "<JWT>"

If your backend requires authentication, pass a valid Bearer token via --token.
"""
import argparse
import asyncio
import os
import random
import string
import time
from pathlib import Path

import aiohttp
import pandas as pd

RESULTS_CSV = Path("scripts/load_test_results.csv")
SAMPLES_DIR = Path("scripts/load_test_samples")
SAMPLES_DIR.mkdir(parents=True, exist_ok=True)

ARABIC_SAMPLE_WORDS = [
    "تقرير", "مبيعات", "القناة", "شهري", "الإجمالي", "المبيعات", "الوحدة", "السعر", "الكمية",
    "نوفمبر", "ديسمبر", "يناير", "فبراير", "مارس", "أبريل", "مايو"
]


def make_sample_excel(index: int, rows: int = 50) -> Path:
    # Build a simple DataFrame with Arabic-like text and numbers
    data = {
        "المنتج": [f"منتج_{index}_{i}" for i in range(rows)],
        "القناة": [random.choice(["تجزئة", "جملة", "عبر الإنترنت"]) for _ in range(rows)],
        "الشهر": [random.choice(ARABIC_SAMPLE_WORDS[:7]) for _ in range(rows)],
        "الكمية": [random.randint(1, 500) for _ in range(rows)],
        "السعر": [round(random.random() * 100, 2) for _ in range(rows)],
    }
    df = pd.DataFrame(data)
    path = SAMPLES_DIR / f"sample_{index}.xlsx"
    df.to_excel(path, index=False)
    return path


async def upload_file(session: aiohttp.ClientSession, url: str, file_path: Path, token: str | None):
    start = time.time()
    data = aiohttp.FormData()
    data.add_field("file", file_path.open("rb"), filename=file_path.name, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    params = {}
    # Default language = ar
    params["language"] = "ar"
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        async with session.post(f"{url.rstrip('/')}/api/v1/documents/upload", data=data, params=params, headers=headers, timeout=300) as resp:
            text = await resp.text()
            elapsed = time.time() - start
            return resp.status, elapsed, text
    except Exception as e:
        return None, None, str(e)


async def run_load_test(backend_url: str, count: int, concurrency: int, token: str | None):
    # Generate sample files
    files = [make_sample_excel(i, rows=50) for i in range(count)]

    connector = aiohttp.TCPConnector(limit_per_host=concurrency)
    timeout = aiohttp.ClientTimeout(total=600)
    async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
        sem = asyncio.Semaphore(concurrency)

        async def worker(fp: Path):
            async with sem:
                status, elapsed, body = await upload_file(session, backend_url, fp, token)
                if status is None:
                    print(f"Uploaded {fp.name}: ERROR -> {body}")
                else:
                    print(f"Uploaded {fp.name}: status={status} elapsed={elapsed:.2f}s")
                return fp.name, status, elapsed, body

        tasks = [asyncio.create_task(worker(fp)) for fp in files]
        results = await asyncio.gather(*tasks)

    # Save results
    import csv

    with open(RESULTS_CSV, "w", newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(["filename", "status", "elapsed", "response_preview"])
        for row in results:
            fn, status, elapsed, body = row
            preview = (body[:250] + "...") if isinstance(body, str) and len(body) > 250 else body
            w.writerow([fn, status, elapsed, preview])

    # Summary
    elapsed_list = [r[2] for r in results if r[1] and r[2]]
    successes = sum(1 for r in results if r[1] and 200 <= r[1] < 300)
    failures = len(results) - successes
    if elapsed_list:
        print("\n=== Load test summary ===")
        print(f"Total uploads: {len(results)}")
        print(f"Successes: {successes}, Failures: {failures}")
        print(f"Mean latency: {sum(elapsed_list)/len(elapsed_list):.2f}s")
        print(f"Median latency: {sorted(elapsed_list)[len(elapsed_list)//2]:.2f}s")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=60, help="Number of sample files to generate/upload")
    parser.add_argument("--concurrency", type=int, default=4, help="Concurrent upload workers")
    parser.add_argument("--backend", type=str, default="http://127.0.0.1:8000", help="Backend base URL")
    parser.add_argument("--token", type=str, default=None, help="Optional Bearer token for auth")
    args = parser.parse_args()

    asyncio.run(run_load_test(args.backend, args.count, args.concurrency, args.token))
