# Agent toolbox: the MCP server for VTT Lightmap Tracer (specs/001-agent-toolbox/plan.md).
# Serves MCP at http://<host>:8000/mcp; Compose checks /health (compose.yaml).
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
# The Universal VTT schema the export tools load (research.md R9). The package is installed
# editable, so it runs from /app/src and finds the schema at /app/contracts, as it does in a
# checkout.
COPY contracts ./contracts
RUN uv sync --frozen --no-dev

RUN useradd --uid 10001 --user-group --no-create-home toolbox \
    && mkdir /data \
    && chown toolbox:toolbox /data

ENV PATH=/app/.venv/bin:$PATH
USER toolbox

# Fail the build if the installed package or OpenCV cannot be imported.
RUN python -c "import cv2, toolbox; print('toolbox', toolbox.__version__, 'opencv', cv2.__version__)"
# Fail the build if the export tools cannot load the Universal VTT schema.
RUN python -c "from toolbox.tools.validate_uvtt import uvtt_schema; print('uvtt schema', uvtt_schema()['\$id'])"

VOLUME /data
EXPOSE 8000

# The MCP server (research.md R2). Any other toolbox command can replace it, as in
# `docker compose run --rm toolbox toolbox propose_grids --input ...`.
CMD ["toolbox", "serve"]
