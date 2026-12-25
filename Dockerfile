##############################################################################
# AegisReview AI — production image (multi-stage, non-root, healthchecked)
#
# One image runs the whole application: FastAPI backend + the static SPA it
# serves. The same image runs the background worker with a different command
# (`python -m aegis.worker`) — see docker-compose.yml / deploy/kubernetes/.
#
# Build (reproducible: pinned base image + fully pinned requirements):
#   docker build -t aegisreview:local .
# Run:
#   docker run --rm -p 8000:8000 -e SECRET_KEY=change-me aegisreview:local
#
# Secrets are NEVER baked in: everything arrives at runtime via environment
# variables (DATABASE_URL, SECRET_KEY, REDIS_URL, SUPER_ADMIN_*). See
# docs/DOCKER.md.
##############################################################################

# ---- stage 1: builder — resolve pinned wheels -----------------------------
FROM python:3.11.11-slim-bookworm AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build
COPY requirements.txt ./
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --upgrade pip \
 && /opt/venv/bin/pip install -r requirements.txt

# ---- stage 2: runtime — minimal, non-root ---------------------------------
FROM python:3.11.11-slim-bookworm AS runtime

LABEL org.opencontainers.image.title="AegisReview AI" \
      org.opencontainers.image.description="Deterministic static security analysis (SAST) with BYOK AI-assisted review" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.source="https://github.com/Eagle-AS0/aegisreview-ai"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PATH="/opt/venv/bin:$PATH"

# libpq5 keeps psycopg2-binary happy on slim images; no compilers, no build
# toolchain in the runtime layer.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpq5 \
 && rm -rf /var/lib/apt/lists/*

# non-root user (fixed uid/gid for Kubernetes runAsUser / NFS mounts)
RUN groupadd --gid 10001 aegis && useradd --uid 10001 --gid 10001 --no-create-home aegis

COPY --from=builder /opt/venv /opt/venv
WORKDIR /app
COPY --chown=aegis:aegis aegis/ ./aegis/
COPY --chown=aegis:aegis run.py samples/ ./

# writable scratch for job artifacts / sqlite-in-dev; mount a volume here in
# production (JOBS_DATA_DIR=/data/jobs). Created as root (chown needs it),
# then everything after USER runs as the unprivileged runtime user.
RUN mkdir -p /data/jobs && chown -R aegis:aegis /data
ENV JOBS_DATA_DIR=/data/jobs

USER aegis

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status==200 else 1)"]

CMD ["python", "-m", "uvicorn", "aegis.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
