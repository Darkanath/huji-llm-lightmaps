# The data file of a run, `data_version` 1.2.0

In 1.2.0 the `missing` and `extra` of `portals` are stretches of portal length: of a
reference portal with no traced portal within the portal distance, of a traced portal with
no reference portal within it (spec FR-016, the owner's decisions of T031 and after it).
The shape is 1.1.0's. In 1.1.0 they were whole portals left over by the one-to-one
matching. 1.1.0 added the four lengths of `portals`, whose found and right are by length;
a file of 1.0.0 has none of them, its portals' found and right being by count. Both older
versions are still read. A file of 1.1.0 or later without the lengths is not a data file.

`<results_dir>/<date>-<label>.json`. UTF-8 JSON, keys in the order below, one space of
indentation, a line feed at the end. Every number is unrounded. A value that is not known
or not a number is `null`. The file holds no date, no label and no folder, so the same
traces, references and settings always give the same bytes (SC-007).

A JSON Schema of this shape is committed as `evaluation/contracts/data-file.schema.json`,
written from the code's own model; a test holds the two together and validates every data
file the suite writes.

```jsonc
{
  "data_version": "1.2.0",
  "settings": {
    "wall_distance_cells": 0.25,
    "portal_distance_cells": 0.25,
    "portal_length_tolerance": 0.25,
    "light_distance_cells": 1.0,
    "blocked_share": 0.5,
    "walls_off_step_cells": 0.01,
    "overlap_tolerance_cells": 1e-09,
    "same_score_tolerance": 1e-09
  },
  "picture_settings_sha256": "…",          // the picture settings and the drawing's version
  "references": [
    {
      "map": "castle",
      "file": "castle.dd2vtt",
      "sha256": "…",
      "grid": { "columns": 25, "rows": 25, "cell_size_px": 70, "origin": { "x": 0, "y": 0 } },
      "wall_polylines": 8,
      "wall_pieces": 168,
      "wall_length": 193.5,
      "portals": 17,
      "lights": 6
    }
  ],
  "counts": {
    "given": 29, "scored": 29, "not_scored": 0, "skipped": 0,
    "stage_not_given": 0, "record_and_export_disagree": 0
  },
  "rows": [
    {
      "trace": "8ee54db9df0d48cd8d6b38393cf5d4ce",   // the trace id, or an export's file name
      "trace_id": "8ee54db9df0d48cd8d6b38393cf5d4ce", // null for an export alone
      "record_file": "20261214T151726Z-8ee54db9df0d48cd8d6b38393cf5d4ce.jsonl",
      "export_file": null,
      "scored_from": "record",                        // "record" or "export"
      "record_reason": null,                          // why the record gave no items, when the
                                                      // trace is scored from its export for that
      "export_agrees": null,                          // true, false; null with one source
      "map": "castle",
      "stage": "team, final prompts",                 // or "stage not given"
      "stage_uncertain": null,                        // or the reason, from the stage list
      "name": "castle-seg-sol",                       // from the stage list, or null
      "traced_by": "team",                            // "single agent", "team", null
      "way": "team, segmented",                       // as data-model.md section 8
      "segmented": true,
      "tiles": 4,
      "models": [                                     // one entry when every role has the same
        { "roles": ["orchestrator", "walls", "portals", "lights", "reviewer"],
          "id": "openai-sol", "name": "Sol", "effort": "medium" }
      ],
      "model_group": "Sol, medium",
      "ending": "completed",
      "failed_tiles": [],
      "grid_unconfirmed": null,                       // true, false; null from a record alone
      "started_at": "2026-12-14T15:17:26.892Z",
      "elapsed_seconds": 454.53217692498583,
      "cost": { "amount": "1.017666", "currency": "USD" },
      "walls": {
        "pieces": 134,
        "reference_length": 193.5, "traced_length": 201.3,
        "found_length": 176.4, "right_length": 178.0,
        "found": 0.9116, "right": 0.8842, "combined": 0.8977, "off": 0.07
      },
      "portals": {
        "reference": 17, "traced": 12, "matched": 12,
        "reference_length": 16.2, "traced_length": 12.0,  // from 1.1.0; absent in 1.0.0
        "found_length": 12.0, "right_length": 12.0,
        "found": 0.7407, "right": 1.0, "combined": 0.8511,  // by length from 1.1.0
        // From 1.2.0 stretches of portal length, by their ends; an extra one with its
        // portal's id. In 1.1.0 and 1.0.0, the whole portals left over by the matching.
        "missing": [ { "a": { "x": 17.9, "y": 22.0 }, "b": { "x": 17.1, "y": 22.0 } } ],
        "extra":   [ { "id": "p-tl-e", "a": { "x": 6.0, "y": 3.25 }, "b": { "x": 6.0, "y": 4.0 } } ],
        "blocked": [ { "a": { "x": 17.9, "y": 22.0 }, "b": { "x": 17.1, "y": 22.0 }, "covered": 1.0 } ]
      },
      "lights": {
        "reference": 6, "traced": 6, "matched": 6,
        "found": 1.0, "right": 1.0, "combined": 1.0,
        "missing": [ ],
        "extra":   [ ]                                // { "id": …, "position": { "x": …, "y": … } }
      },
      "picture": "pictures/8ee54db9df0d48cd8d6b38393cf5d4ce-3f9a0c21d7be.webp"
    }
  ],
  "not_scored": [
    { "trace": "55c24499…", "file": "20261213T095923Z-55c24499….jsonl",
      "reason": "no reference", "detail": "map-1000x800.png" }
  ],
  "skipped": [ "turns.jsonl" ]
}
```

The numbers of this example are made up; the counts of the castle's reference are not.

## Rules a reader may rely on

- `counts.given` is the number of traces after joining: a record and its export in one
  folder count once, a record found twice counts once, and skipped files are not counted.
  `given` equals `scored` plus `not_scored`; `scored` is the length of `rows`,
  `not_scored` that of `not_scored`, `skipped` that of `skipped`.
- `picture` is relative to the results folder and names a WebP file.
- `picture_settings_sha256` covers the picture settings and the version of the drawing
  code. Two files with the same `settings`, the same reference fingerprints and the same
  value here name the same pictures.
- `rows` are ordered by `map`, then `started_at` (null last), then `trace`. `trace` is
  unique in a file.
- `found` is `null` exactly when the reference count (or length) is 0; `right` is `null`
  exactly when the traced count (or length) is 0; `combined` is `null` exactly when `found`
  is; `walls.off` is `null` exactly when `found_length` is 0.
- `blocked` is a subset of `missing`, by position.
- `reason` is one of: `not scorable from the record`, `record version not known`,
  `no reference`, `grid differs from the reference's`, `cannot be read`.
- `cost.amount` is the record's own text. Means of cost are taken in decimal arithmetic.
