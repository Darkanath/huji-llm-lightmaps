import { describe, expect, it } from "vitest";

import shared from "../../../contracts/workspace/v1/examples/grid-cases.json";
import {
  calculateGrid,
  exactFitSuggestions,
  nearestUsableColumns,
  parseColumns,
  type GridResult,
} from "./grid";

/** What a case of the shared file expects: a usable grid or a refusal. */
type ExpectedUsable = {
  columns: number;
  rows: number;
  cell_size_px: number;
  crop_right_px: number;
  crop_bottom_px: number;
  exact: boolean;
};
type ExpectedRefusal = { kind: string; nearest_columns?: number | null };
type Expected = ExpectedUsable | ExpectedRefusal;

/** The result the module must give for what a case expects. */
function resultFor(expected: Expected): unknown {
  if (!("kind" in expected)) return { usable: true, ...expected };
  if (expected.kind === "crop_too_large") {
    return { usable: false, kind: expected.kind, nearest_columns: expected.nearest_columns };
  }
  return { usable: false, kind: expected.kind };
}

describe("the shared cases of the grid rule", () => {
  it("holds at least the thirty cases SC-005 asks for", () => {
    expect(shared.cases.length).toBeGreaterThanOrEqual(30);
  });

  it.each(shared.cases)("$name", (entry) => {
    const result = calculateGrid(entry.width, entry.height, entry.columns, entry.max_columns);
    expect(result).toEqual(resultFor(entry.expected as Expected));
  });

  it("says a grid is exact only when both crops are zero", () => {
    for (const entry of shared.cases) {
      const result = calculateGrid(entry.width, entry.height, entry.columns, entry.max_columns);
      if (result.usable) {
        expect(result.exact).toBe(result.crop_right_px === 0 && result.crop_bottom_px === 0);
      }
    }
  });
});

describe("the grid rule", () => {
  it("refuses a number of columns that is not whole", () => {
    expect(calculateGrid(2800, 2100, 2.5, 60)).toEqual({
      usable: false,
      kind: "columns_out_of_range",
    });
  });

  it("refuses a number of columns that is not a number", () => {
    const refused: GridResult = { usable: false, kind: "columns_out_of_range" };
    expect(calculateGrid(2800, 2100, Number.NaN, 60)).toEqual(refused);
    expect(calculateGrid(2800, 2100, Number.POSITIVE_INFINITY, 60)).toEqual(refused);
  });

  it("takes the maximum from its parameter", () => {
    expect(calculateGrid(1000, 1000, 100, 100).usable).toBe(true);
    expect(calculateGrid(1000, 1000, 100, 99)).toEqual({
      usable: false,
      kind: "columns_out_of_range",
    });
  });
});

describe("nearest usable columns", () => {
  const refusedByCrop = shared.cases.filter(
    (entry) => "kind" in entry.expected && entry.expected.kind === "crop_too_large",
  );

  it.each(refusedByCrop)("$name", (entry) => {
    const expected = (entry.expected as ExpectedRefusal).nearest_columns;
    expect(nearestUsableColumns(entry.width, entry.height, entry.columns, entry.max_columns)).toBe(
      expected,
    );
  });

  it("gives the smaller of two equally near", () => {
    // 55 wide: 10 columns leaves a whole cell; 9 (cell 6, crop 1) and 11 (cell 5, no crop)
    // are both usable and both one away.
    expect(calculateGrid(55, 40, 9, 60).usable).toBe(true);
    expect(calculateGrid(55, 40, 11, 60).usable).toBe(true);
    expect(nearestUsableColumns(55, 40, 10, 60)).toBe(9);
  });

  it("gives the nearer one when it is the larger", () => {
    expect(nearestUsableColumns(101, 101, 30, 60)).toBe(33);
  });

  it("looks no further than the maximum", () => {
    expect(nearestUsableColumns(101, 101, 42, 60)).toBe(50);
    expect(nearestUsableColumns(101, 101, 42, 45)).toBe(33);
  });

  it("gives none when no number of columns is usable", () => {
    // 7 by 1 with at most 5 columns: 1 to 3 have no complete row, 4 and 5 leave 3 and 2
    // pixels beside a cell of 1.
    expect(nearestUsableColumns(7, 1, 4, 5)).toBeNull();
  });
});

describe("exact-fit suggestions", () => {
  it.each(shared.suggestion_cases)("$name", (entry) => {
    expect(
      exactFitSuggestions(
        entry.width,
        entry.height,
        entry.current_columns,
        entry.max_columns,
        entry.suggestion_count,
      ),
    ).toEqual(entry.expected);
  });

  it("puts the smaller first of two equally near the current value", () => {
    // 2800 by 2100 has the exact fits 4, 8, 16, 20, 28, 40 and 56 columns. From 34:
    // 28 and 40 are both 6 away, then 20 (14), 16 (18), 56 (22), 8 (26), 4 (30).
    expect(exactFitSuggestions(2800, 2100, 34, 60, 6)).toEqual([
      { columns: 28, rows: 21 },
      { columns: 40, rows: 30 },
      { columns: 20, rows: 15 },
      { columns: 16, rows: 12 },
      { columns: 56, rows: 42 },
      { columns: 8, rows: 6 },
    ]);
  });

  it("keeps the smaller when the count cuts between two equally near", () => {
    expect(exactFitSuggestions(2800, 2100, 34, 60, 1)).toEqual([{ columns: 28, rows: 21 }]);
  });

  it("removes the trivial pairs before the count is applied", () => {
    // 300 by 600 from 1 column: 1x2 is the nearest exact fit and is trivial (one column),
    // so a count of 1 gives the next one, not nothing.
    expect(exactFitSuggestions(300, 600, 1, 60, 1)).toEqual([{ columns: 2, rows: 4 }]);
    // 100 by 10 from 10 columns: 10x1 is trivial (one row).
    expect(exactFitSuggestions(100, 10, 10, 60, 1)).toEqual([{ columns: 20, rows: 2 }]);
    // 6 by 4 from 6 columns: 6x4 is trivial (a cell of one pixel).
    expect(exactFitSuggestions(6, 4, 6, 60, 1)).toEqual([{ columns: 3, rows: 2 }]);
  });

  it("never offers the value already in the field, even when it is an exact fit", () => {
    expect(exactFitSuggestions(2800, 2100, 40, 60, 1)).toEqual([{ columns: 28, rows: 21 }]);
    const offered = exactFitSuggestions(2800, 2100, 40, 60, 6).map((pair) => pair.columns);
    expect(offered).not.toContain(40);
  });

  it("offers only pairs that fill the image exactly", () => {
    for (const pair of exactFitSuggestions(1000, 800, 30, 60, 6)) {
      const grid = calculateGrid(1000, 800, pair.columns, 60);
      expect(grid).toMatchObject({ usable: true, exact: true, rows: pair.rows });
    }
  });
});

describe("parsing the text of the columns field", () => {
  const none = { kind: "none" };
  const outOfRange = { kind: "columns_out_of_range" };

  it("reads an empty field as no value and no error", () => {
    expect(parseColumns("", 60)).toEqual(none);
  });

  it("reads a field of only spaces as no value and no error", () => {
    expect(parseColumns("   ", 60)).toEqual(none);
    expect(parseColumns("\t", 60)).toEqual(none);
  });

  it("reads digits as a number of columns", () => {
    expect(parseColumns("40", 60)).toEqual({ kind: "columns", columns: 40 });
    expect(parseColumns("1", 60)).toEqual({ kind: "columns", columns: 1 });
    expect(parseColumns("60", 60)).toEqual({ kind: "columns", columns: 60 });
  });

  it("reads digits with spaces around them", () => {
    expect(parseColumns("  40 ", 60)).toEqual({ kind: "columns", columns: 40 });
  });

  it.each(["2.5", "0", "abc", "-5", "61"])("refuses %j as out of range", (text) => {
    expect(parseColumns(text, 60)).toEqual(outOfRange);
  });

  it.each(["4 0", "40px", "1e1", "+5", "4,0", "40.0"])(
    "refuses %j, which is not only digits",
    (text) => {
      expect(parseColumns(text, 60)).toEqual(outOfRange);
    },
  );

  it("refuses a number too long to hold", () => {
    expect(parseColumns("9".repeat(400), 60)).toEqual(outOfRange);
  });

  it("takes the maximum from its parameter", () => {
    expect(parseColumns("61", 100)).toEqual({ kind: "columns", columns: 61 });
    expect(parseColumns("41", 40)).toEqual(outOfRange);
  });
});
