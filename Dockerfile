FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ASE_RUNS_DIR=/data/runs \
    ASE_LOG_JSON=1 \
    ASE_PRODUCTION=1 \
    ASE_SESSION=always_open

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY api ./api
COPY company ./company
COPY engine ./engine
COPY exchange ./exchange
COPY simulation ./simulation
COPY traders ./traders
COPY main.py ./main.py

RUN mkdir -p /data/runs
# Do not declare Docker VOLUME — Railway rejects it; attach a Railway Volume at /data instead.

EXPOSE 8000

# Railway: single service = API + embedded live worker (do not set ASE_SEPARATE_WORKER=1).
# Compose overrides the command for a sibling worker process.
# Ensure the volume mount exists, then bind to $PORT (Railway) or 8000.
CMD ["sh", "-c", "mkdir -p \"${ASE_RUNS_DIR:-/data/runs}\" && exec uvicorn api.app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
