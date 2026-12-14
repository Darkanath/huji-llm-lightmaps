# The trace evaluation (specs/005-trace-evaluation/plan.md, "The container"). A command, not
# a service: Compose runs it with no network, as the owner's user, with the repository's
# folders mounted under /repo (compose.yaml). The image holds only the code; the references,
# the records and the settings reach it through those mounts.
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
RUN uv sync --frozen --no-dev

ENV PATH=/app/.venv/bin:$PATH

# Fail the build if the installed package or Pillow cannot be imported, or Pillow cannot
# write WebP, the pictures' format.
RUN python -c "import evaluation, PIL, PIL.features as f; assert f.check('webp'), 'no WebP'; print('pillow', PIL.__version__, 'webp', f.version('webp'))"

# Compose sets the user (the owner's, so the files written are the owner's), the working
# folder /repo and the arguments: `docker compose run --rm evaluation score ...`.
ENTRYPOINT ["evaluate"]
