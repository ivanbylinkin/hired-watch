FROM python:3.12-slim

# System deps: pandoc (md->html), weasyprint libs (html->pdf), node (Claude Code)
RUN apt-get update && apt-get install -y --no-install-recommends \
        pandoc \
        libpango-1.0-0 libpangocairo-1.0-0 libcairo2 libgdk-pixbuf-2.0-0 \
        fonts-liberation \
        curl ca-certificates gnupg \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y nodejs \
    && npm install -g @anthropic-ai/claude-code \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Non-root user; Claude Code refuses some operations as root anyway
RUN useradd -m jobwatch && mkdir -p /data && chown -R jobwatch:jobwatch /data /app
USER jobwatch

ENV JOBWATCH_DB=/data/jobwatch.db \
    TAILOR_OUTPUT_DIR=/data/tailored

EXPOSE 8080

# Baked into the image so every runtime (incl. Coolify preview deployments,
# which don't always honor the compose healthcheck) reports health via
# `docker inspect`. Gate on /livez (process-up only, no db) so a busy worker
# or a cold/contended Postgres can't mark the container unhealthy and get it
# dropped from Traefik's backend pool → app-wide 504s. Db readiness is a
# separate monitor (/health, for uptime alerting only). Generous timeout +
# start-period cover app boot + first import of the heavy deps.
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD curl -f http://localhost:8080/livez || exit 1

# Shell form (with exec, so uvicorn is PID 1 and receives SIGTERM for graceful
# shutdown) to allow ${UVICORN_WORKERS} expansion. Multiple workers so one
# request blocked on an inline LLM call (up to ~90s) can't starve the whole
# app; override UVICORN_WORKERS per host RAM (workers x DB pool max_size must
# stay under Postgres max_connections). --timeout-keep-alive 65 keeps origin
# connections alive longer than Traefik's idle so the origin doesn't close a
# pooled keep-alive mid-reuse (a source of transient 502/504 after deploys).
CMD exec uvicorn jobwatch.app:app --host 0.0.0.0 --port 8080 \
    --workers ${UVICORN_WORKERS:-2} --timeout-keep-alive 65
