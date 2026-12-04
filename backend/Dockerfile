# CHA-BAGAN OPS AI — platform API + operator UI image
FROM python:3.11-slim

WORKDIR /app

# git: the git_pr remediation adapter runs real git (R11) on a local mirror repo
RUN apt-get update && apt-get install -y --no-install-recommends git     && rm -rf /var/lib/apt/lists/*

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

# API by default; the same image runs the outbox worker with `python -m app.worker` (R17).
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8080"]
