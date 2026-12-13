FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MANDI_DATA=/app/data MANDI_CACHE=/app/.cache MANDI_STATIC=/app/static MANDI_TRACES=/app/traces
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install ".[test]"
COPY data ./data
COPY static ./static
COPY tests ./tests
COPY scripts ./scripts
COPY README.md ./
COPY compose.yaml ./
# Build the read-only database at image build time: a broken or changed CSV fails the build, not the demo.
RUN python -c "from mandi_desk.db import store; s = store(); print('database ready, data ends', s.last_date)"
# The service runs as a plain user that owns only what it writes: its traces, and the pytest cache (the README
# offers to run the tests in this image).
RUN useradd --create-home desk && mkdir -p /app/traces /app/.pytest_cache \
    && chown desk /app/traces /app/.pytest_cache
USER desk
EXPOSE 8080
CMD ["python", "-m", "mandi_desk.app"]
