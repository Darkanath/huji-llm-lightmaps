/**
 * The grid rule of the workspace contract (contracts/workspace/v1/README.md, "The grid
 * rule"; spec FR-022 to FR-025), as the screen applies it while the user types. The
 * backend applies the same rule when a grid is confirmed, and its answer is final.
 *
 * Pure functions. Nothing here is imported from the application, and every limit is a
 * parameter: the maximum number of columns and the number of suggestions come from the
 * settings the backend reports.
 */

/** A number of columns the image can take. */
export type UsableGrid = {
  usable: true;
  columns: number;
  rows: number;
  cell_size_px: number;
  crop_right_px: number;
  crop_bottom_px: number;
  /** Both crops are zero. */
  exact: boolean;
};

/** A number of columns refused for a reason that carries nothing else. */
export type PlainRefusal = {
  usable: false;
  kind: "columns_out_of_range" | "cell_too_small" | "no_complete_row";
};

/** A number of columns refused because the right or bottom crop is a cell or more. */
export type CropRefusal = {
  usable: false;
  kind: "crop_too_large";
  /** The usable number of columns nearest the refused one; null when none is usable. */
  nearest_columns: number | null;
};

export type RefusedGrid = PlainRefusal | CropRefusal;
export type GridRefusalKind = RefusedGrid["kind"];
export type GridResult = UsableGrid | RefusedGrid;

/** A pair that fills the image exactly, offered as a one-click suggestion. */
export type ExactFit = { columns: number; rows: number };

/** What the text of the columns field holds. */
export type ParsedColumns =
  | { kind: "none" }
  | { kind: "columns"; columns: number }
  | { kind: "columns_out_of_range" };

/** Steps 1 to 5 of the rule without the nearest usable value, which needs the rule itself. */
function applyRule(
  width: number,
  height: number,
  columns: number,
  maxColumns: number,
): UsableGrid | GridRefusalKind {
  // Step 1: a whole number from 1 to the maximum.
  if (!Number.isInteger(columns) || columns < 1 || columns > maxColumns) {
    return "columns_out_of_range";
  }
  // Step 2: the largest whole cell for which the columns fit the width.
  const cell = Math.floor(width / columns);
  if (cell < 1) return "cell_too_small";
  // Step 3: the largest whole number of such cells that fit the height.
  const rows = Math.floor(height / cell);
  if (rows < 1) return "no_complete_row";
  // Step 4: what is left over on each edge.
  const cropRight = width - columns * cell;
  const cropBottom = height - rows * cell;
  // Step 5: a crop of one cell or more is refused.
  if (cropRight >= cell || cropBottom >= cell) return "crop_too_large";
  return {
    usable: true,
    columns,
    rows,
    cell_size_px: cell,
    crop_right_px: cropRight,
    crop_bottom_px: cropBottom,
    exact: cropRight === 0 && cropBottom === 0,
  };
}

/**
 * The usable number of columns, from 1 to the maximum, nearest to `columns`; of two equally
 * near, the smaller; null when none is usable.
 */
export function nearestUsableColumns(
  width: number,
  height: number,
  columns: number,
  maxColumns: number,
): number | null {
  let nearest: number | null = null;
  let nearestDistance = Number.POSITIVE_INFINITY;
  // Rising order with a strict comparison keeps the smaller of two equally near.
  for (let candidate = 1; candidate <= maxColumns; candidate += 1) {
    const distance = Math.abs(candidate - columns);
    if (distance >= nearestDistance) continue;
    if (typeof applyRule(width, height, candidate, maxColumns) === "string") continue;
    nearest = candidate;
    nearestDistance = distance;
  }
  return nearest;
}

/**
 * The grid that `columns` gives on an image of `width` by `height` pixels, or the first
 * refusal that applies. Consent to a crop (step 6) is not decided here.
 */
export function calculateGrid(
  width: number,
  height: number,
  columns: number,
  maxColumns: number,
): GridResult {
  const outcome = applyRule(width, height, columns, maxColumns);
  if (typeof outcome !== "string") return outcome;
  if (outcome === "crop_too_large") {
    return {
      usable: false,
      kind: outcome,
      nearest_columns: nearestUsableColumns(width, height, columns, maxColumns),
    };
  }
  return { usable: false, kind: outcome };
}

/**
 * The pairs that fill the image exactly with at most `maxColumns` columns, nearest
 * `currentColumns` first (of two equally near, the smaller first), at most
 * `suggestionCount` of them. A pair with one column, one row or a cell of one pixel is
 * trivial and is left out before the count is applied. The current value is never
 * among them: a suggestion that changes nothing is not offered.
 */
export function exactFitSuggestions(
  width: number,
  height: number,
  currentColumns: number,
  maxColumns: number,
  suggestionCount: number,
): ExactFit[] {
  const fits: ExactFit[] = [];
  for (let candidate = 1; candidate <= maxColumns; candidate += 1) {
    const grid = applyRule(width, height, candidate, maxColumns);
    if (typeof grid === "string" || !grid.exact) continue;
    if (grid.columns === 1 || grid.rows === 1 || grid.cell_size_px === 1) continue;
    if (grid.columns === currentColumns) continue;
    fits.push({ columns: grid.columns, rows: grid.rows });
  }
  // The sort is stable and the list is in rising order, so of two equally near the
  // smaller stays first.
  fits.sort(
    (a, b) => Math.abs(a.columns - currentColumns) - Math.abs(b.columns - currentColumns),
  );
  return fits.slice(0, Math.max(0, suggestionCount));
}

/**
 * Reads the text of the columns field. An empty field, or one of only spaces, is no value
 * and no error. Digits, with or without spaces around them, are a number of columns when
 * from 1 to the maximum. Anything else is out of range.
 */
export function parseColumns(text: string, maxColumns: number): ParsedColumns {
  const trimmed = text.trim();
  if (trimmed === "") return { kind: "none" };
  if (!/^\d+$/.test(trimmed)) return { kind: "columns_out_of_range" };
  const columns = Number(trimmed);
  if (!Number.isInteger(columns) || columns < 1 || columns > maxColumns) {
    return { kind: "columns_out_of_range" };
  }
  return { kind: "columns", columns };
}
