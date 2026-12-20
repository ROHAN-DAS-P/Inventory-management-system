# Backend image: Python + Django, served by gunicorn on port 8000.
FROM python:3.12-slim

# No .pyc files in the image; print logs immediately (no output buffering).

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

# Install dependencies first, in their own layer: Docker reuses it from cache as long as
# requirements.txt is unchanged, so code-only changes rebuild quickly.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Then copy the source code (.dockerignore keeps .venv, .env and caches out).
COPY . .
RUN chmod +x entrypoint.sh

EXPOSE 8000
# entrypoint.sh migrates (and optionally seeds), then runs CMD:
# gunicorn with 3 worker processes, each handling requests independently.
ENTRYPOINT ["./entrypoint.sh"]
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3"]
