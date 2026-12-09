# Agent toolbox: the MCP server for VTT Lightmap Tracer (specs/001-agent-toolbox/plan.md).
# The container command and the health check are added with the server (task T082).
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
RUN uv sync --frozen --no-dev --no-editable

RUN useradd --uid 10001 --user-group --no-create-home toolbox \
    && mkdir /data \
    && chown toolbox:toolbox /data

ENV PATH=/app/.venv/bin:$PATH
USER toolbox

# Fail the build if the installed package or OpenCV cannot be imported.
RUN python -c "import cv2, toolbox; print('toolbox', toolbox.__version__, 'opencv', cv2.__version__)"

VOLUME /data
EXPOSE 8000
