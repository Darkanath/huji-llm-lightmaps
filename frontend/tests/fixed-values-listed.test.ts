// @vitest-environment node
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { basename, join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

// Fixed values that carry no unit (SC-015, T119). no-fixed-values.test.ts finds numbers
// with a unit of size; a plain `const ZOOM_STEP = 1.5` passes it unseen. This test finds
// the rest and requires each to be named in data-model.md section 5, "Fixed on purpose",
// with its reason, so that a value that traces to nothing cannot be added silently.
//   1. named numeric constants in the screen's code;
//   2. odd percentages and decimal opacities in style files other than the tokens;
//   3. every timeout and size directive of nginx.conf;
//   4. the theme the page starts in, which must equal the configured default.

const frontend = fileURLToPath(new URL("..", import.meta.url));
const repository = join(frontend, "..");
const src = join(frontend, "src");

const section5 = ((): string => {
  const text = readFileSync(
    join(repository, "specs/002-ui-workspace/data-model.md"),
    "utf8",
  );
  const start = text.indexOf("### Fixed on purpose");
  expect(start, "data-model.md has no 'Fixed on purpose' section").toBeGreaterThan(-1);
  return text.slice(start);
})();

function walk(folder: string): string[] {
  if (!existsSync(folder)) return [];
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    return entry.isDirectory() ? walk(path) : [path];
  });
}
const rel = (path: string): string => relative(src, path).split(sep).join("/");
const files = walk(src).map((path) => ({ file: rel(path), text: readFileSync(path, "utf8") }));

/** Never the screen's own: generated from the contract, tests, and the gallery's demo page. */
const exempt = (file: string): boolean =>
  file.startsWith("contract/generated/") ||
  file.startsWith("design/gallery/") ||
  /\.test\.tsx?$/.test(file);

describe("named constants of the screen", () => {
  const CONSTANT = /^\s*(?:export )?const ([A-Z][A-Z0-9_]*)(?:: *\w+)? *= *(-?[0-9][0-9_.]*) *;/gm;
  /** 0, 1 and -1 are positions and signs, not values. */
  const TRIVIAL = new Set(["0", "1", "-1"]);
  const found = files
    .filter(({ file }) => /\.tsx?$/.test(file) && !exempt(file))
    .flatMap(({ file, text }) =>
      [...text.matchAll(CONSTANT)]
        .filter((match) => !TRIVIAL.has(match[2]!))
        .map((match) => ({ file, constant: match[1]!, value: match[2]! })),
    );

  it("finds the constants it is meant to find", () => {
    const names = found.map((entry) => entry.constant);
    expect(names).toEqual(expect.arrayContaining(["ZOOM_STEP", "WHEEL_NOTCH", "KEY_STEP_OF_AREA"]));
  });

  it.each(found.map((entry) => [entry.constant, entry.file, entry.value]))(
    "%s (%s = %s) is named in data-model.md section 5",
    (constant) => {
      expect(section5).toContain("`" + constant + "`");
    },
  );
});

describe("style files", () => {
  /** Full and half extents are ratios; every other percentage and every decimal opacity is a value. */
  const ODD = /(?<![\w.-])(?:(?!(?:0|50|100)%)\d+(?:\.\d+)?%|(?<=opacity: )0\.\d+)/g;
  const found = files
    .filter(({ file }) => file.endsWith(".css") && file !== "design/tokens.css")
    .flatMap(({ file, text }) =>
      [...new Set(text.match(ODD) ?? [])].map((value) => ({ file: basename(file), value })),
    );

  it("finds the values it is meant to find", () => {
    expect(found.map((entry) => entry.value)).toEqual(expect.arrayContaining(["120%", "16.6667%"]));
  });

  it.each(found.map((entry) => [entry.file, entry.value]))(
    "%s: %s is named in data-model.md section 5",
    (file, value) => {
      expect(section5).toContain("`" + file + ": " + value + "`");
    },
  );
});

describe("nginx.conf", () => {
  const text = readFileSync(join(frontend, "nginx.conf"), "utf8");
  const directives = [
    ...new Set(
      [...text.matchAll(/^\s*(proxy_\w*timeout|resolver_timeout|client_max_body_size) +\S+;/gm)].map(
        (match) => match[1]!,
      ),
    ),
  ];

  it("finds its timeouts", () => {
    expect(directives).toEqual(
      expect.arrayContaining(["proxy_read_timeout", "proxy_connect_timeout", "client_max_body_size"]),
    );
  });

  it.each(directives)("%s is named in data-model.md section 5", (directive) => {
    expect(section5).toContain("`" + directive + "`");
  });

  it("the resolver's cache time is named", () => {
    expect(section5).toContain("`resolver valid`");
  });
});

describe("the theme the page starts in", () => {
  it("equals the configured default, so that the same value is not two", () => {
    const toml = readFileSync(join(repository, "config/lightmaps.toml"), "utf8");
    const configured = /^default_theme *= *"(\w+)"/m.exec(toml)?.[1];
    const page = /<html[^>]* data-theme="(\w+)"/.exec(
      readFileSync(join(frontend, "index.html"), "utf8"),
    )?.[1];
    expect(configured).toBeDefined();
    expect(page).toBe(configured);
  });
});
