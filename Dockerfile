FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ASE_RUNS_DIR=/data/runs \
    ASE_LOG_JSON=1 \
    ASE_PRODUCTION=1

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
VOLUME ["/data"]

EXPOSE 8000

# Default command is the API. Compose overrides for the worker.
# Railway sets $PORT; compose/local default to 8000.
CMD ["sh", "-c", "uvicorn api.app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
