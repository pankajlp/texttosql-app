# ---- Build a small, production-ish image for the FastAPI app ----
FROM python:3.12-slim

# Don't buffer stdout/stderr (better logs in CloudWatch), no .pyc files
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DB_PATH=/data/texttosql.db

WORKDIR /app

# Install deps first so Docker caches this layer when only code changes
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the application
COPY app ./app
COPY static ./static

# SQLite file lives here; declared as a volume so data can persist
RUN mkdir -p /data
VOLUME ["/data"]

EXPOSE 8000

# App Runner / ECS health checks can hit /health
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request,sys; \
        sys.exit(0) if urllib.request.urlopen('http://localhost:8000/health').status==200 else sys.exit(1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
