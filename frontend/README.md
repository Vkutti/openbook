# Artificial Exchange UI

Midnight Exchange terminal for replaying recorded simulation runs.

## Dev

```bash
# terminal 1 — API
cd ..
uvicorn api.app:app --host 127.0.0.1 --port 8000

# terminal 2 — UI
npm install
npm run dev
```

Open http://127.0.0.1:5173

Record a run first if `runs/` is empty:

```bash
python main.py --days 5 --seed 42 --record --no-plot
```

Vite proxies `/api` → `http://127.0.0.1:8000` and `/ws` → the same host.
