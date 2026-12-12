#!/usr/bin/env bash
# Makes standin/fixtures/sample.dd2vtt, the one file the stand-in gives for every download
# (specs/002-ui-workspace/research.md R15, spec FR-092).
#
#   standin/scripts/make_sample.sh        from any directory
#
# The file is a real Universal VTT document, made with the toolbox's command line from a
# small plain image that this script generates: a room of five walls with one door and one
# light, on a map of 8 by 6 cells. The image is generated, not taken from
# toolbox/samples/maps, so the file stays a few kilobytes.
#
# It needs uv and the toolbox project in toolbox/. The toolbox's store is a temporary
# directory, removed at the end; nothing is written to /data or to data/.
#
# The result is committed. The stand-in never runs this script and never imports the
# toolbox; the script is not in the stand-in's image (standin/.dockerignore). Run it again
# when the toolbox's validation or its export changes, and commit the new file. With the
# same toolbox and the same Pillow, two runs give the same bytes.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TOOLBOX_DIR="$REPO_ROOT/toolbox"
FIXTURE="$REPO_ROOT/standin/fixtures/sample.dd2vtt"

# The map: 400 by 300 pixels in one colour, cells of 50 pixels, so 8 by 6 cells.
WIDTH_PX=400
HEIGHT_PX=300
CELL_SIZE_PX=50
COLOUR="#b8a88a"

command -v uv >/dev/null || { echo "make_sample: uv is not installed" >&2; exit 1; }
[ -f "$TOOLBOX_DIR/pyproject.toml" ] || { echo "make_sample: no toolbox project in $TOOLBOX_DIR" >&2; exit 1; }

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT
STORE="$WORK_DIR/store"
mkdir "$STORE"

# The toolbox's own environment, as its lock file gives it; the lock file is not changed.
in_toolbox() {
  uv run --frozen --project "$TOOLBOX_DIR" "$@"
}

# Runs one toolbox command on the temporary store and prints its output. A failed tool
# prints its error body on standard output and exits with 1; the body is shown and the
# script stops.
toolbox() {
  local output
  if ! output="$(in_toolbox toolbox --data-dir "$STORE" "$@")"; then
    echo "make_sample: toolbox $1 failed:" >&2
    echo "$output" >&2
    exit 1
  fi
  echo "$output"
}

# Prints one field of a JSON object read from standard input, as JSON.
json_field() {
  in_toolbox python -c 'import json, sys; print(json.dumps(json.load(sys.stdin)[sys.argv[1]]))' "$1"
}

# 1. The image: a flat colour, with no metadata and no timestamp.
in_toolbox python - "$WORK_DIR/plain.png" "$WIDTH_PX" "$HEIGHT_PX" "$COLOUR" <<'PY'
import sys

from PIL import Image

path, width, height, colour = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
Image.new("RGB", (width, height), colour).save(path, format="PNG", optimize=True)
PY

# 2. Into the store. The command prints the image's identifier.
IMAGE_ID="$(toolbox import-image "$WORK_DIR/plain.png")"

# 3. The document. The room is 6 by 4 cells, one cell in from each edge of the map. Its
# bottom side has a door one cell wide; the light is in the middle of the room. The grid is
# given and confirmed, so the document is not flagged as built from an unconfirmed grid.
cat >"$WORK_DIR/assemble.json" <<JSON
{
  "image_id": "$IMAGE_ID",
  "grid": {
    "cell_size_px": $CELL_SIZE_PX,
    "origin_px": {"x_px": 0, "y_px": 0},
    "source": "given",
    "confirmed": true
  },
  "geometry": {
    "unit": "grid",
    "walls": [
      {"id": "w1", "a": {"x": 1, "y": 1}, "b": {"x": 7, "y": 1}},
      {"id": "w2", "a": {"x": 7, "y": 1}, "b": {"x": 7, "y": 5}},
      {"id": "w3", "a": {"x": 7, "y": 5}, "b": {"x": 5, "y": 5}},
      {"id": "w4", "a": {"x": 4, "y": 5}, "b": {"x": 1, "y": 5}},
      {"id": "w5", "a": {"x": 1, "y": 5}, "b": {"x": 1, "y": 1}}
    ],
    "doors": [
      {"id": "d1", "a": {"x": 4, "y": 5}, "b": {"x": 5, "y": 5}, "state": "closed"}
    ],
    "lights": [
      {"id": "l1", "position": {"x": 4, "y": 3}, "range": 4, "color": "#ffd28a", "intensity": 1}
    ]
  }
}
JSON
ASSEMBLED="$(toolbox assemble_uvtt --input "$WORK_DIR/assemble.json")"
DOCUMENT_ID="$(json_field document_id <<<"$ASSEMBLED" | tr -d '"')"

# 4. The toolbox's own check. A document it does not accept is not exported.
VALIDATED="$(toolbox validate_uvtt --input - <<<"{\"document_id\": \"$DOCUMENT_ID\"}")"
if [ "$(json_field valid <<<"$VALIDATED")" != "true" ]; then
  echo "make_sample: validate_uvtt does not accept the document:" >&2
  echo "$VALIDATED" >&2
  exit 1
fi

# 5. Out of the store, into the stand-in's fixtures.
toolbox export-document "$DOCUMENT_ID" "$FIXTURE" >/dev/null

echo "make_sample: wrote $FIXTURE ($(wc -c <"$FIXTURE") bytes)"
