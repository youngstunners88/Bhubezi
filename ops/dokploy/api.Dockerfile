# The FastAPI app, for running outside Vercel. Build context: the repository root.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt ops/dokploy/requirements-server.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-server.txt
COPY backend/main.py ./
COPY backend/bhubezi_api ./bhubezi_api
RUN useradd --system --no-create-home bhubezi
USER bhubezi
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --start-interval=2s \
  CMD ["python", "-c", "import json, sys, urllib.request as u; sys.exit(json.load(u.urlopen('http://127.0.0.1:8000/api/health', timeout=8))['database'] != 'ok')"]
# No access log: a poll every 5 s per user would fill it.
# Rate limits and housekeeping locks live in MongoDB, so several workers are safe.
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port 8000 --workers ${WEB_CONCURRENCY:-2} --no-server-header --no-access-log"]
