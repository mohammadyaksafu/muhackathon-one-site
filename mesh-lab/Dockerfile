# One small image for the lab's helper services (ledger, load generator, GitOps sync).
FROM python:3.11-slim
RUN pip install --no-cache-dir pyyaml==6.0.2
WORKDIR /lab
COPY ledger.py loadgen.py gitops.py ./
ENV PYTHONUNBUFFERED=1
