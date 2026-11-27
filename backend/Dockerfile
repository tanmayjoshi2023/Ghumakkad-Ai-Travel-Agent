FROM python:3.11-slim

ENV APP_ENV=production \
    PYTHONUNBUFFERED=1 \
    POETRY_VIRTUALENVS_CREATE=false

WORKDIR /app

RUN pip install --no-cache-dir poetry==2.5.2

COPY pyproject.toml poetry.lock README.md ./
RUN poetry install --only main --no-root --no-interaction

COPY agents ./agents
COPY backend ./backend
COPY migrations ./migrations
COPY alembic.ini ./alembic.ini

EXPOSE 8000

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
