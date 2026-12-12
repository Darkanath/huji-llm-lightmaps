# The real backend of the workspace screen (specs/003-single-pass-trace/plan.md, "Containers").
# Serves the workspace contract at http://<host>:8000/api/v1; Compose checks
# /api/v1/settings (compose.yaml). Built like the stand-in's image (standin/Dockerfile).
FROM ghcr.io/astral-sh/uv:0.13.13 AS uv

FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install --yes --no-install-recommends python3 ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=uv /uv /usr/local/bin/uv

# Use the system Python 3.12; never download one.
ENV UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/bin/python3 \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Dependencies first, so a source change does not reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
# The prompt files. The package is installed editable, so it runs from /app/src and finds them
# at /app/prompts, as it does in a checkout.
COPY prompts ./prompts
RUN uv sync --frozen --no-dev

# The toolbox's user, uid 10001, so that either container may be the first to initialise the
# shared store volume and both can write it (research.md R7). /records holds trace records.
RUN useradd --uid 10001 --user-group --no-create-home tracer \
    && mkdir /data /records \
    && chown tracer:tracer /data /records

ENV PATH=/app/.venv/bin:$PATH
USER tracer

# Fail the build if the installed package or its command line cannot be imported.
RUN python -c "import tracer, tracer.cli; print('tracer', tracer.__version__)"

VOLUME /data /records
EXPOSE 8000

# The configuration is not in the image: $LIGHTMAPS_CONFIG names the mounted file, and the
# service refuses to start without it. The API keys reach it as environment variables only.
CMD ["tracer", "serve"]
