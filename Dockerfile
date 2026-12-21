# PlanWise API
FROM python:3.13-slim

# No .pyc files in the image; logs appear immediately instead of being buffered.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

# Dependencies first, in their own layer: Docker reuses it until the lock file changes, so
# editing application code does not reinstall everything.
# --require-hashes: every package must be byte-for-byte the one that was locked and tested.
COPY requirements.lock ./
RUN pip install --root-user-action=ignore --require-hashes -r requirements.lock

COPY app ./app

# Run as an unprivileged user: a bug in the app does not mean root in the container.
# The files stay owned by root, so the app cannot modify its own code either.
RUN useradd --system --uid 10001 --no-create-home planwise
USER planwise

EXPOSE 8000

# python:slim has no curl, so the health check uses the standard library.
HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

# Exec form (a JSON list): uvicorn is process 1 and receives SIGTERM from `docker stop`,
# so the shutdown hook runs and closes the database pool.
# The client address comes from X-Forwarded-For only for proxies listed in the
# FORWARDED_ALLOW_IPS variable (default: 127.0.0.1). One worker process on purpose: the rate
# limiter and the AI cache live in memory. Requests still run in parallel, in threads.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-server-header"]
