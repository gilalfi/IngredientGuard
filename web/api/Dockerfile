# Multi-stage build for the IngredientGuard Web API.
#
# Stage 1 installs the Python wheel set into a virtualenv; stage 2 copies
# the runtime-only surface into a slim image, runs as a non-root user,
# and starts uvicorn via the `create_app` factory. The pipeline package
# travels in as a sibling directory so `analyze_text` is importable at
# runtime — the two surfaces share the same bytes, per ADR-0001.

FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Deps only — no source yet, so Docker's layer cache stays warm across
# edits to app/*.py.
RUN pip install \
    "fastapi>=0.110" \
    "uvicorn[standard]>=0.30" \
    "slowapi>=0.1.9"


FROM python:3.12-slim AS runtime

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH="/srv/pipeline:/srv/web/api" \
    # Dataset is baked into the image under /srv/data/samples; override
    # via Fly env var if you want to swap in a full OFF+USDA build.
    INGREDIENTGUARD_DATASET="/srv/data/samples"

COPY --from=builder /opt/venv /opt/venv

WORKDIR /srv

# The repo build context must be the *repo root* (see fly.toml), so the
# COPYs below pick up pipeline/ and web/api/ side by side.
COPY pipeline/ /srv/pipeline/
COPY web/api/   /srv/web/api/
COPY data/samples/ /srv/data/samples/

# Drop privileges.
RUN groupadd --system app && useradd --system --gid app --home-dir /srv --shell /sbin/nologin app \
 && chown -R app:app /srv
USER app

EXPOSE 8080

# `--factory` tells uvicorn to call create_app() rather than import a
# module-level `app`. Workers kept at 1 so slowapi's in-memory bucket
# stays coherent — switch to a redis Limiter storage if we ever scale
# beyond one machine.
CMD ["python", "-m", "uvicorn", "app.main:create_app", \
     "--factory", \
     "--host", "0.0.0.0", \
     "--port", "8080", \
     "--workers", "1", \
     "--proxy-headers", \
     "--forwarded-allow-ips", "*"]
