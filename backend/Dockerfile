# CHA-BAGAN OPS AI — platform API + operator UI image
FROM python:3.11-slim

WORKDIR /app

# deps first for layer caching (runtime-only; dev/test deps live in requirements.txt)
COPY requirements-runtime.txt .
RUN pip install --no-cache-dir -r requirements-runtime.txt

# application code + the data it replays
COPY app ./app
COPY config ./config
COPY fixtures ./fixtures
COPY models ./models

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

EXPOSE 8080

# a worker/analysis split is R17/14A; for now the API process serves the UI too.
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8080"]
