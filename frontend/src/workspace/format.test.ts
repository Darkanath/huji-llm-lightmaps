import { describe, expect, it } from "vitest";

import {
  fileNameParts,
  formatDuration,
  formatFileSize,
  formatList,
  formatMoney,
  formatNumber,
  formatPixels,
  formatZoom,
} from "./format";

describe("formatNumber", () => {
  it("puts a separator between thousands", () => {
    expect(formatNumber(0)).toBe("0");
    expect(formatNumber(60)).toBe("60");
    expect(formatNumber(999)).toBe("999");
    expect(formatNumber(1000)).toBe("1,000");
    expect(formatNumber(8192)).toBe("8,192");
    expect(formatNumber(1234567)).toBe("1,234,567");
  });
});

describe("formatPixels", () => {
  it("gives the number with thousands separators and the unit", () => {
    expect(formatPixels(640)).toBe("640 px");
    expect(formatPixels(8192)).toBe("8,192 px");
    expect(formatPixels(16384)).toBe("16,384 px");
  });
});

describe("fileNameParts", () => {
  it("keeps the last characters of the name and its extension in the ending", () => {
    expect(fileNameParts("crypt-entrance.png")).toEqual({ start: "crypt-entr", end: "ance.png" });
    expect(fileNameParts("the sunken temple, level 2.webp")).toEqual({
      start: "the sunken temple, lev",
      end: "el 2.webp",
    });
  });

  it("always gives back the whole name, unchanged, in its two parts", () => {
    for (const name of ["a.png", "cave.jpeg", "notes", ".hidden", "archive.tar.gz", "Крипта – 2ᵉ (地下 ñ).png", "🗺️🗺️🗺️🗺️🗺️🗺️.png", ""]) {
      const { start, end } = fileNameParts(name);
      expect(start + end).toBe(name);
    }
  });

  it("puts a short name wholly in the ending", () => {
    expect(fileNameParts("a.png")).toEqual({ start: "", end: "a.png" });
    expect(fileNameParts("cave.png")).toEqual({ start: "", end: "cave.png" });
  });

  it("treats a name without an extension, or one that only starts with a dot, as all name", () => {
    expect(fileNameParts("battlemap")).toEqual({ start: "battl", end: "emap" });
    expect(fileNameParts(".hidden-map")).toEqual({ start: ".hidden", end: "-map" });
  });

  it("does not take a long last part after a dot for an extension", () => {
    expect(fileNameParts("map v2.final version of the crypt")).toEqual({
      start: "map v2.final version of the c",
      end: "rypt",
    });
  });

  it("never cuts a character in two", () => {
    expect(fileNameParts("ab🗺🗺🗺🗺.png")).toEqual({ start: "ab", end: "🗺🗺🗺🗺.png" });
  });
});

describe("formatFileSize", () => {
  it("counts a megabyte as 1,048,576 bytes", () => {
    expect(formatFileSize(1_048_576)).toBe("1 MB");
    expect(formatFileSize(25 * 1_048_576)).toBe("25 MB");
    expect(formatFileSize(26_214_400)).toBe("25 MB");
    // Not megabytes of 1,000,000 bytes.
    expect(formatFileSize(25_000_000)).toBe("23.8 MB");
  });

  it("keeps one decimal at most and drops a zero decimal", () => {
    expect(formatFileSize(1_572_864)).toBe("1.5 MB");
    expect(formatFileSize(27_892_122)).toBe("26.6 MB");
    expect(formatFileSize(0)).toBe("0 MB");
  });

  it("separates thousands", () => {
    expect(formatFileSize(2048 * 1_048_576)).toBe("2,048 MB");
  });

  it("writes a size too small to show in megabytes in kilobytes of 1,024 bytes, so a file is never 0 MB", () => {
    expect(formatFileSize(14_901)).toBe("14.6 KB");
    expect(formatFileSize(52_428)).toBe("51.2 KB");
    // From here it shows in megabytes.
    expect(formatFileSize(52_429)).toBe("0.1 MB");
    expect(formatFileSize(1024)).toBe("1 KB");
  });

  it("and one too small for that in bytes", () => {
    expect(formatFileSize(21)).toBe("21 bytes");
    expect(formatFileSize(1)).toBe("1 byte");
  });

  it("follows the value given: a different limit gives a different text", () => {
    expect(formatFileSize(10 * 1_048_576)).toBe("10 MB");
    expect(formatFileSize(50 * 1_048_576)).toBe("50 MB");
  });
});

describe("formatDuration", () => {
  it("gives seconds below a minute, with one decimal at most", () => {
    expect(formatDuration(0)).toBe("0 s");
    expect(formatDuration(4.24)).toBe("4.2 s");
    expect(formatDuration(30)).toBe("30 s");
    expect(formatDuration(59.9)).toBe("59.9 s");
  });

  it("gives minutes and whole seconds from a minute on", () => {
    expect(formatDuration(60)).toBe("1 min 0 s");
    expect(formatDuration(72.4)).toBe("1 min 12 s");
    expect(formatDuration(599.6)).toBe("10 min 0 s");
    expect(formatDuration(3599)).toBe("59 min 59 s");
  });

  it("never shows sixty seconds", () => {
    expect(formatDuration(59.96)).toBe("1 min 0 s");
    expect(formatDuration(119.7)).toBe("2 min 0 s");
  });

  it("gives hours and minutes from an hour on", () => {
    expect(formatDuration(3600)).toBe("1 h 0 min");
    expect(formatDuration(3725)).toBe("1 h 2 min");
    expect(formatDuration(3599.8)).toBe("1 h 0 min");
  });

  it("treats a negative or unusable number as nothing elapsed", () => {
    expect(formatDuration(-3)).toBe("0 s");
    expect(formatDuration(Number.NaN)).toBe("0 s");
  });
});

describe("formatMoney", () => {
  it("writes the amount in its currency", () => {
    expect(formatMoney({ amount: 2, currency: "USD" })).toBe("$2.00");
    expect(formatMoney({ amount: 0.42, currency: "USD" })).toBe("$0.42");
    expect(formatMoney({ amount: 1234.5, currency: "USD" })).toBe("$1,234.50");
    expect(formatMoney({ amount: 0.42, currency: "EUR" })).toBe("€0.42");
    expect(formatMoney({ amount: 0, currency: "USD" })).toBe("$0.00");
  });

  it("uses the currency's own number of decimals", () => {
    expect(formatMoney({ amount: 120, currency: "JPY" })).toBe("¥120");
  });

  it("keeps a small cost visible instead of rounding it to nothing", () => {
    expect(formatMoney({ amount: 0.0042, currency: "USD" })).toBe("$0.0042");
    expect(formatMoney({ amount: 0.135, currency: "USD" })).toBe("$0.135");
  });

  it("shows a currency without a symbol by its code", () => {
    expect(formatMoney({ amount: 3.5, currency: "CHF" })).toBe("CHF 3.50");
  });

  it("does not throw on a currency code it cannot use", () => {
    expect(formatMoney({ amount: 3.5, currency: "??" })).toBe("3.5 ??");
  });
});

describe("formatList", () => {
  it("reads as part of a sentence", () => {
    expect(formatList([])).toBe("");
    expect(formatList(["PNG"])).toBe("PNG");
    expect(formatList(["PNG", "JPG"])).toBe("PNG or JPG");
    expect(formatList(["PNG", "JPG", "WebP"])).toBe("PNG, JPG, or WebP");
  });

  it("joins with 'and' when asked", () => {
    expect(formatList(["PNG", "JPG"], "and")).toBe("PNG and JPG");
    expect(formatList(["PNG", "JPG", "WebP"], "and")).toBe("PNG, JPG, and WebP");
  });

  it("keeps the labels and their order as given", () => {
    expect(formatList(["WebP", "AVIF", "PNG", "TIFF"])).toBe("WebP, AVIF, PNG, or TIFF");
  });
});

describe("formatZoom", () => {
  it("gives a whole percentage", () => {
    expect(formatZoom(100)).toBe("100%");
    expect(formatZoom(800)).toBe("800%");
    expect(formatZoom(37.4)).toBe("37%");
    expect(formatZoom(66.666)).toBe("67%");
    expect(formatZoom(1600)).toBe("1,600%");
  });
});
