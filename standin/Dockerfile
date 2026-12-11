# Stand-in backend of the workspace screen (specs/002-ui-workspace/plan.md, "Stand-in").
# Serves the workspace contract at http://<host>:8000/api/v1; Compose checks
# /api/v1/settings (compose.yaml). Built like the toolbox's image (toolbox/Dockerfile).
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
# The scenario files and the sample download. The package is installed editable, so it runs
# from /app/src and finds them at /app/scenarios and /app/fixtures, as it does in a checkout.
# $STANDIN_SCENARIOS may name another scenario folder.
COPY scenarios ./scenarios
COPY fixtures ./fixtures
RUN uv sync --frozen --no-dev

RUN useradd --uid 10001 --user-group --no-create-home standin

ENV PATH=/app/.venv/bin:$PATH
USER standin

# Fail the build if the installed package, its application, its scenario folder or the sample
# download is missing.
RUN python -c "import standin, standin.app; from standin.cli import SCENARIOS_DIR; from standin.app import SAMPLE_FILE; assert any(SCENARIOS_DIR.glob('*.json')), SCENARIOS_DIR; assert SAMPLE_FILE.is_file(), SAMPLE_FILE; print('standin', standin.__version__, 'scenarios', SCENARIOS_DIR, 'sample', SAMPLE_FILE)"

EXPOSE 8000

# The configuration is not in the image: $LIGHTMAPS_CONFIG names the mounted file, and the
# service refuses to start without it.
CMD ["standin", "serve"]
