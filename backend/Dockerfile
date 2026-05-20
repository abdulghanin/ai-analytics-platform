FROM python:3.11-slim

# System dependencies for PDF/Excel processing
RUN apt-get update && apt-get install -y \
    build-essential \
    libpq-dev \
    libpoppler-cpp-dev \
    poppler-utils \
    ghostscript \
    libgl1 \
    libglib2.0-0 \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --upgrade pip && \
    pip install --default-timeout=1000 --retries 10 --no-cache-dir -r requirements.txt

# Pre-download embedding model during build (cached layer)
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-m3')" || true

COPY . .

# Create upload directory
RUN mkdir -p /app/uploads

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
