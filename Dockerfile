# Use Python 3.11 as base image
FROM python:3.11-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    AGENTFORGE_DB_PATH=/app/data/agentforge.db

# Create non-root runtime user
RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser

# Install dependencies cleanly
COPY requirements.txt .
RUN pip install --upgrade pip && \
    pip install -r requirements.txt

# Copy application code with least-privilege ownership
COPY --chown=appuser:appgroup . .

# Create writable runtime directories for logs and SQLite persistence
RUN mkdir -p /app/logs /app/data && chown -R appuser:appgroup /app/logs /app/data

USER appuser

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=30s --start-period=10s --retries=3 \
    CMD python -c "import requests; r = requests.get('http://localhost:8501/_stcore/health', timeout=5); r.raise_for_status()" || exit 1

CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]
