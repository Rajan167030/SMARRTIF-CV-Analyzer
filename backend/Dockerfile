FROM python:3.11-slim

WORKDIR /app

# System deps for pdfplumber (PDF parsing) and sentence-transformers (torch wheels)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PYTHONUNBUFFERED=1
EXPOSE 5000

# gunicorn, not the Flask dev server, for anything beyond local development.
# 2 workers by default: each worker loads its own copy of the sentence-transformer
# models, so size worker count to available memory rather than CPU count alone.
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "--timeout", "120", "app:app"]
