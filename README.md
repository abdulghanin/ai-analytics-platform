# AI Analytics Platform

Enterprise bilingual analytics platform for document ingestion, RAG chat, statistical analysis, forecasting, anomaly detection, and AI-generated ECharts dashboards.

The stack uses FastAPI, Next.js, PostgreSQL, Redis, Qdrant, local multilingual embeddings, and OpenAI-compatible chat models.

## Features

- Upload and process PDF, CSV, XLS, and XLSX files
- Store spreadsheet rows in PostgreSQL for analytics
- Chunk document content and index embeddings in Qdrant
- Ask document-grounded questions with citations
- Run descriptive statistics, forecasts, and anomaly detection
- Generate Apache ECharts configs from natural language
- Arabic RTL and English LTR frontend support

## Tech Stack

| Layer | Tools |
| --- | --- |
| Frontend | Next.js 15, React 19, TypeScript, Tailwind CSS, ECharts |
| Backend | FastAPI, Python 3.11, SQLAlchemy async, Pydantic v2 |
| Data | PostgreSQL 16, Redis 7, Qdrant |
| AI | OpenAI API, BAAI/bge-m3 embeddings, sentence-transformers |
| Processing | pandas, openpyxl, xlrd, pdfplumber, chardet |

## Repository Layout

```text
ai-analytics-platform/
  backend/
    app/
      api/
      core/
      models/
      pipelines/
      schemas/
      services/
    main.py
    requirements.txt
    .env
    venv/
  frontend/
    src/
    package.json
  nginx/
  docker-compose.yml
  .env.example
  README.md
```

## Environment Files

There are two environment contexts:

| File | Used by | Notes |
| --- | --- | --- |
| `.env` at repo root | Docker Compose | Compose reads this automatically. |
| `backend/.env` | Local backend command | Loaded by Pydantic when running `uvicorn` from `backend/`. |

Do not commit real API keys. If a key was ever committed or shared, rotate it.

Minimum local `backend/.env`:

```env
DATABASE_URL=postgresql+asyncpg://analytics:analytics_secret@localhost:5432/analytics_db
REDIS_URL=redis://:redis_secret@localhost:6379/0

QDRANT_HOST=localhost
QDRANT_PORT=6333
QDRANT_HTTPS=false
QDRANT_API_KEY=qdrant_secret

OPENAI_API_KEY=sk-your-key
OPENAI_MODEL=gpt-4o-mini
OPENAI_MAX_TOKENS=1600
OPENAI_TIMEOUT=120
OPENAI_BASE_URL=https://api.openai.com/v1

JWT_SECRET_KEY=super_secret_jwt_key_minimum_32_chars_change_me
JWT_ALGORITHM=HS256
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=60
JWT_REFRESH_TOKEN_EXPIRE_DAYS=30

CORS_ORIGINS=http://localhost:3000,http://frontend:3000

MAX_UPLOAD_SIZE_MB=100
EMBEDDING_MODEL=BAAI/bge-m3
QDRANT_COLLECTION=analytics_docs
RAG_TOP_K=6
RAG_SCORE_THRESHOLD=0.25
RAG_MAX_CONTEXT_TOKENS=4000
RAG_MAX_HISTORY_MESSAGES=8
TABULAR_RAG_MAX_ROWS=2000
DEBUG=false
```

Important: `DEBUG` must be `true` or `false`, not values like `release`.

## Quick Start: Local Backend + Local Frontend

This is the recommended development flow on Windows.

### 1. Start Docker Desktop

Open Docker Desktop from the Windows Start menu and wait until the Docker engine is running.

Verify:

```powershell
docker version
```

If you see an error like `failed to connect to the docker API at npipe...dockerDesktopLinuxEngine`, Docker Desktop is not running yet.

### 2. Start Infrastructure

From the repo root:

```powershell
cd C:\ai-analytics-platform
docker compose up -d postgres redis qdrant
```

Check containers:

```powershell
docker ps
```

Expected services:

- `analytics_postgres`
- `analytics_redis`
- `analytics_qdrant`

### 3. Activate Backend Virtualenv

The virtualenv is under `backend\venv`, not repo-root `\venv`.

```powershell
cd C:\ai-analytics-platform
.\backend\venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, use:

```powershell
.\backend\venv\Scripts\activate.bat
```

If the virtualenv does not exist:

```powershell
cd C:\ai-analytics-platform\backend
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Run Backend

```powershell
cd C:\ai-analytics-platform\backend
python -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Backend URLs:

| URL | Purpose |
| --- | --- |
| http://127.0.0.1:8000 | API root |
| http://127.0.0.1:8000/health | Health check |
| http://127.0.0.1:8000/docs | Swagger docs when `DEBUG=true` |

### 5. Run Frontend

Open a second terminal:

```powershell
cd C:\ai-analytics-platform\frontend
npm install
npm run dev
```

Frontend URL:

```text
http://localhost:3000
```

## Full Docker Stack

Use this when you want every service in Docker.

Create or update root `.env` first. You can start from:

```powershell
copy .env.example .env
```

Then edit `.env` and set `OPENAI_API_KEY`.

Run:

```powershell
docker compose up -d --build
```

Stop:

```powershell
docker compose down
```

Stop and delete volumes:

```powershell
docker compose down -v
```

Warning: `docker compose down -v` deletes PostgreSQL, Redis, Qdrant, and upload volumes.

## Common Commands

Backend import check:

```powershell
cd C:\ai-analytics-platform\backend
.\venv\Scripts\python.exe -c "import main; print('backend import ok')"
```

Database initialization check:

```powershell
cd C:\ai-analytics-platform\backend
.\venv\Scripts\python.exe -c "import asyncio; from app.core.database import init_db; asyncio.run(init_db()); print('db ok')"
```

Frontend type check:

```powershell
cd C:\ai-analytics-platform\frontend
npx tsc --noEmit --incremental false
```

Logs:

```powershell
docker compose logs -f postgres
docker compose logs -f redis
docker compose logs -f qdrant
docker compose logs -f backend
docker compose logs -f frontend
```

Health:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

## API Routes

Authentication:

```http
POST /api/v1/auth/register
POST /api/v1/auth/login
POST /api/v1/auth/refresh
GET  /api/v1/auth/me
```

Documents:

```http
POST /api/v1/documents/upload
GET  /api/v1/documents
GET  /api/v1/documents/{id}
POST /api/v1/documents/{id}/reprocess
DELETE /api/v1/documents/{id}
```

Chat:

```http
POST /api/v1/chat/conversations
GET  /api/v1/chat/conversations
POST /api/v1/chat/stream
```

Analytics:

```http
GET  /api/v1/analytics/dashboard
GET  /api/v1/analytics/documents/{id}/stats
GET  /api/v1/analytics/documents/{id}/forecast
GET  /api/v1/analytics/documents/{id}/anomalies
POST /api/v1/analytics/charts/generate
```

## Processing Flow

1. User uploads a file.
2. Backend detects file type.
3. File processor extracts text, tables, and spreadsheet rows.
4. Rows are stored in PostgreSQL.
5. Text/table content is chunked for RAG.
6. Embeddings are generated with `BAAI/bge-m3`.
7. Chunks are indexed in Qdrant.
8. Chat and chart generation retrieve relevant context.

## Troubleshooting

### Docker API Connection Error

Error:

```text
failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine
```

Fix:

1. Start Docker Desktop.
2. Wait until the engine is running.
3. Retry `docker compose up -d postgres redis qdrant`.

### Virtualenv Path Not Found

Wrong:

```powershell
\venv\Scripts\Activate
```

Correct from repo root:

```powershell
.\backend\venv\Scripts\Activate.ps1
```

Correct from backend folder:

```powershell
.\venv\Scripts\Activate.ps1
```

### PostgreSQL Connection Refused

Error:

```text
Connect call failed ('127.0.0.1', 5432)
```

Cause: PostgreSQL is not running or port `5432` is not exposed.

Fix:

```powershell
cd C:\ai-analytics-platform
docker compose up -d postgres
docker ps
```

Local backend must use:

```env
DATABASE_URL=postgresql+asyncpg://analytics:analytics_secret@localhost:5432/analytics_db
```

Docker backend must use service hostname:

```env
DATABASE_URL=postgresql+asyncpg://analytics:analytics_secret@postgres:5432/analytics_db
```

### Root OPENAI_API_KEY Warning in Docker

Warning:

```text
The "OPENAI_API_KEY" variable is not set. Defaulting to a blank string.
```

If you only start infrastructure:

```powershell
docker compose up -d postgres redis qdrant
```

you can ignore it.

If you start the backend in Docker, add `OPENAI_API_KEY` to root `.env`.

### Qdrant SSL Error

Error:

```text
WRONG_VERSION_NUMBER
```

Fix for local development:

```env
QDRANT_HTTPS=false
```

Qdrant dashboard:

```text
http://localhost:6333/dashboard
```

### Duplicate PostgreSQL Index or Table

If schema creation fails because an old object already exists, reset local volumes:

```powershell
docker compose down -v
docker compose up -d postgres redis qdrant
```

This deletes local data.

## Security Notes

- Never commit `.env` or real API keys.
- Rotate any key that has been pasted into logs, chat, or source control.
- Use strong JWT secrets.
- Restrict CORS in production.
- Use HTTPS in production.
- Prefer managed PostgreSQL and managed secret storage for production.

## Production Notes

- Run the full stack behind Nginx or a cloud load balancer.
- Use persistent volumes or managed services.
- Disable debug docs unless explicitly needed.
- Add monitoring, log aggregation, and backups.
- Consider a background worker for large document processing.

## License

MIT License

## Author

Abdulghani Ibrahim

AI Engineer - RAG Systems - AI Analytics - Agentic AI
