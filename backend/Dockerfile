# FastAPI backend. Build context is the repo root (see docker-compose.yml).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Same layout as the repo: app/config.py finds data/ two levels up, so code lives
# in /app/backend and the data volume is mounted at /app/data.
WORKDIR /app/backend

# Install dependencies first so code edits don't reinstall them.
COPY backend/pyproject.toml ./
RUN mkdir app && touch app/__init__.py && pip install -e . && rm -rf app

COPY backend/app ./app
COPY backend/migrations ./migrations
COPY backend/scripts ./scripts
COPY backend/alembic.ini ./

EXPOSE 8000

# Apply migrations, then serve. The API key comes from the environment (env_file: .env).
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
