FROM python:3.13-slim

# Tesseract OCR with the English language pack.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt requirements-optional.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-optional.txt

# OCRia-nano model for CPU OCR (about 78 MB), fetched at build time.
ENV LITEPARSE_MODEL_DIR=/opt/models/liteparse
RUN lit models pull ocria-nano

COPY app ./app
COPY generator ./generator
COPY bench ./bench
COPY tests ./tests
COPY samples ./samples

ENV DATABASE_URL=sqlite:////app/data/gst_inbox.db \
    UPLOAD_DIR=/app/data/uploads
EXPOSE 8000
CMD ["sh", "-c", "EXTRACTOR=local python -m app.cli seed-demo --if-empty && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
