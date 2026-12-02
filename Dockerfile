# PlanWise API
FROM python:3.12-slim

# No .pyc files in the image; logs appear immediately instead of being buffered.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

# Dependencies first, in their own layer: Docker reuses it until pyproject.toml changes,
# so editing application code does not reinstall everything. pyproject.toml stays the only
# place where dependencies are listed.
COPY pyproject.toml ./
RUN python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']))" > /tmp/requirements.txt \
    && pip install --root-user-action=ignore -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt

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
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
