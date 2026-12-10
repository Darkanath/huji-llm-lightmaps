// @vitest-environment node
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

// No fixed values (SC-015, FR-061). Two scans of frontend/src:
//   1. style files: no colour, no length and no font name outside design/tokens.css;
//   2. code: no number with a unit of size, no accepted-format name, and no provider,
//      model or phase name. Those reach the screen through Settings and the contract.
// The names searched for are read from config/lightmaps.toml and the contract's recorded
// examples, so the scan follows the configuration instead of repeating it.

const frontend = fileURLToPath(new URL("..", import.meta.url));
const repository = join(frontend, "..");
const src = join(frontend, "src");

// ---------------------------------------------------------------------------------------
// The allow-list. Every exemption is here, with its reason.
// ---------------------------------------------------------------------------------------

/** The one style file that states values: it is where the tokens are defined. */
const TOKEN_FILE = "design/tokens.css";

/** Generated from the contract and never edited; the contract is fixed on purpose
 *  (data-model.md section 5, "Fixed on purpose"). Exempt from the value scans. */
const GENERATED = "contract/generated/";

/** Tests are not the screen: they state sample files, sizes and names to check the code
 *  against. Exempt from the code scan (never from the style scan). */
const isTest = (file: string): boolean => /\.test\.tsx?$/.test(file);

/** Sizes that may be written in code: a full extent. `0` and `1` carry no unit and are
 *  never matched in the first place. */
const ALLOWED_SIZES = new Set(["100%"]);

/** SVG geometry of the icons: the values of these attributes are coordinates in the
 *  icon's own box, not sizes on the screen, and are skipped by the code scan. */
const SVG_GEOMETRY_ATTRIBUTES = ["d", "points", "viewBox", "transform"];

/** Words a style value may use where a colour is expected. */
const ALLOWED_COLOUR_KEYWORDS = ["transparent", "currentColor", "inherit"];

// ---------------------------------------------------------------------------------------
// Reading the source
// ---------------------------------------------------------------------------------------

function walk(folder: string): string[] {
  if (!existsSync(folder)) return [];
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    return entry.isDirectory() ? walk(path) : [path];
  });
}

const name = (path: string): string => relative(src, path).split(sep).join("/");
const sourceFiles = (): string[] => walk(src).map(name).sort();
const read = (file: string): string => readFileSync(join(src, file), "utf8");

const styleFiles = (): string[] => sourceFiles().filter((file) => file.endsWith(".css") && file !== TOKEN_FILE);
const codeFiles = (): string[] =>
  sourceFiles().filter((file) => /\.tsx?$/.test(file) && !file.startsWith(GENERATED) && !isTest(file));

const withoutBlockComments = (text: string): string => text.replace(/\/\*[\s\S]*?\*\//g, " ");
/** Also removes `//` comments, but not the `//` of an address inside a string. */
const withoutCodeComments = (text: string): string => withoutBlockComments(text).replace(/(^|\s)\/\/.*$/gm, "$1");

// ---------------------------------------------------------------------------------------
// The style scan
// ---------------------------------------------------------------------------------------

const NAMED_COLOURS =
  "black|white|red|green|blue|yellow|orange|purple|gray|grey|silver|maroon|navy|teal|aqua|fuchsia|lime|olive|pink|brown|cyan|magenta|gold|tomato|crimson|coral|salmon|indigo|violet|beige|ivory|khaki|tan";
const FONT_NAMES =
  "Inter|Grotesk|Arial|Helvetica|Roboto|Segoe|Menlo|Consolas|Courier|Cascadia|Monaco|Verdana|Georgia|Times|monospace|sans-serif|serif|system-ui|ui-monospace|ui-sans-serif|cursive|fantasy";

function styleViolations(css: string): string[] {
  const found: string[] = [];
  const text = withoutBlockComments(css);

  // Lengths, anywhere: declarations and media queries alike.
  for (const match of text.matchAll(/(?<![\w#.-])\d*\.?\d+(?:px|rem|em|pt|pc|cm|mm|ch|ex)\b/g)) {
    found.push(`length ${match[0]}`);
  }
  if (/@font-face\b/.test(text)) found.push("@font-face");

  // Colours and font names, in the values of declarations.
  for (const [, property = "", rawValue = ""] of text.matchAll(/([\w-]+)\s*:\s*([^;{}]+)(?=[;}])/g)) {
    const value = rawValue.replace(/var\(\s*--[\w-]+\s*\)/g, "var()");
    for (const match of value.matchAll(/#[0-9a-fA-F]{3,8}\b/g)) found.push(`colour ${match[0]}`);
    for (const match of value.matchAll(/\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(/g)) {
      found.push(`colour ${match[0]}…)`);
    }
    for (const match of value.matchAll(new RegExp(`(?<![\\w-])(?:${NAMED_COLOURS})(?![\\w-])`, "gi"))) {
      if (!ALLOWED_COLOUR_KEYWORDS.includes(match[0])) found.push(`colour ${match[0]}`);
    }
    for (const match of value.matchAll(new RegExp(`(?<![\\w-])(?:${FONT_NAMES})(?![\\w-])`, "g"))) {
      found.push(`font name ${match[0]}`);
    }
    if (property === "font-family" && !/^(?:var\(\)|inherit)$/.test(value.trim())) {
      found.push(`font-family: ${rawValue.trim()}`);
    }
  }
  return found;
}

// ---------------------------------------------------------------------------------------
// The code scan
// ---------------------------------------------------------------------------------------

/** Provider and model identifiers and names, and format names, from the configuration. */
function configuredNames(): { names: string[]; formats: string[] } {
  const toml = readFileSync(join(repository, "config", "lightmaps.toml"), "utf8");
  const workspace = /^\[workspace\]$([\s\S]*?)(?=^\[(?!\[workspace\.)[^\]]+\]$|(?![\s\S]))/m.exec(toml)?.[1] ?? "";
  const everything = workspace.replace(/#.*$/gm, "");
  // The accepted formats are a list of tables, each with an id and a label; both are format
  // names. They are taken out before the provider and model names are read.
  const formatList = /^accepted_formats\s*=\s*\[[\s\S]*?^\]$/m.exec(everything)?.[0] ?? "";
  const uncommented = everything.replace(formatList, "");
  const names = new Set<string>();
  for (const [, value = ""] of uncommented.matchAll(/\b(?:id|name)\s*=\s*"([^"]+)"/g)) {
    names.add(value);
    // Each word of a display name too: "Anthropic Claude" must not hide "Claude".
    for (const word of value.split(/[^A-Za-z0-9]+/)) if (word.length >= 3) names.add(word);
  }
  const formats = new Set<string>();
  for (const [, value = ""] of formatList.matchAll(/\b(?:id|label)\s*=\s*"([^"]+)"/g)) {
    formats.add(value);
  }
  return { names: [...names], formats: [...formats] };
}

/** Phase names: every `phase_started` name in the contract's examples and, once they
 *  exist, in the scripted files of the simulated backend. */
function phaseNames(): string[] {
  const names = new Set<string>();
  const collect = (value: unknown): void => {
    if (Array.isArray(value)) value.forEach(collect);
    else if (typeof value === "object" && value !== null) {
      const record = value as Record<string, unknown>;
      if (record["type"] === "phase_started" && typeof record["name"] === "string") names.add(record["name"]);
      Object.values(record).forEach(collect);
    }
  };
  for (const file of walk(join(repository, "contracts", "workspace", "v1", "examples"))) {
    if (!file.endsWith(".jsonl")) continue;
    for (const line of readFileSync(file, "utf8").split("\n")) if (line.trim() !== "") collect(JSON.parse(line));
  }
  for (const file of walk(join(repository, "standin", "scenarios"))) {
    if (file.endsWith(".json")) collect(JSON.parse(readFileSync(file, "utf8")));
  }
  return [...names];
}

const escape = (text: string): string => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const words = (list: string[]): RegExp =>
  new RegExp(`(?<![A-Za-z0-9])(?:${list.map(escape).join("|")})(?![A-Za-z0-9])`, "gi");

// Names that must never be in code even if the configuration stops listing them.
const KNOWN_NAMES = ["anthropic", "claude", "openai", "gpt", "gemini"];
const KNOWN_FORMATS = ["png", "jpg", "jpeg", "webp"];

function codeViolations(code: string, names: string[], formats: string[], phases: string[]): string[] {
  const found: string[] = [];
  const geometry = new RegExp(`\\b(${SVG_GEOMETRY_ATTRIBUTES.join("|")})=(?:"[^"]*"|'[^']*'|\\{[^}]*\\})`, "g");
  const text = withoutCodeComments(code).replace(geometry, "$1=…");

  // A number with a unit of size: of the screen (44px), or of a file or image (25 MB).
  const sizes = [
    /(?<![\w.#-])\d[\d_.,]*\s?(?:px|rem|pixels?|bytes?|[KMG]i?B|kB|kilobytes?|megabytes?|gigabytes?)(?![A-Za-z0-9])/g,
    /(?<![\w.#-])\d[\d_.]*(?:em|pt|ch|vh|vw|dvh|dvw)(?![A-Za-z0-9])/g,
    // Attached to the number and not followed by an operand, so a remainder is not matched.
    /(?<![\w.#-])\d[\d_.]*%(?![\w(]|\s*[\w(])/g,
  ];
  for (const pattern of sizes) {
    for (const match of text.matchAll(pattern)) {
      if (!ALLOWED_SIZES.has(match[0])) found.push(`size ${match[0]}`);
    }
  }
  for (const match of text.matchAll(words([...KNOWN_FORMATS, ...formats]))) found.push(`format name ${match[0]}`);
  for (const match of text.matchAll(words([...KNOWN_NAMES, ...names]))) found.push(`provider or model name ${match[0]}`);
  if (phases.length > 0) {
    for (const match of text.matchAll(words(phases))) found.push(`phase name ${match[0]}`);
  }
  return found;
}

// ---------------------------------------------------------------------------------------

describe("style files other than design/tokens.css", () => {
  it("state no colour, no length and no font name", () => {
    const violations = styleFiles().flatMap((file) => styleViolations(read(file)).map((found) => `${file}: ${found}`));
    expect(violations).toEqual([]);
  });

  it("are found, and the token file is among the source files", () => {
    expect(sourceFiles()).toContain(TOKEN_FILE);
    expect(styleFiles()).toContain("design/base.css");
  });

  it("the scan catches each kind of value", () => {
    expect(styleViolations(".a { color: #fff; }")).toEqual(["colour #fff"]);
    expect(styleViolations(".a { background: rgb(0 0 0 / 0.5); }")).toEqual(["colour rgb(…)"]);
    expect(styleViolations(".a { border-color: white }")).toEqual(["colour white"]);
    expect(styleViolations(".a { padding: 0 12px; }")).toEqual(["length 12px"]);
    expect(styleViolations(".a { font-size: 0.875rem; }")).toEqual(["length 0.875rem"]);
    expect(styleViolations("@media (min-width: 1024px) { .a { margin: 0; } }")).toEqual(["length 1024px"]);
    expect(styleViolations(".a { font-family: Inter, sans-serif; }")).toEqual([
      "font name Inter",
      "font name sans-serif",
      "font-family: Inter, sans-serif",
    ]);
    expect(styleViolations("@font-face { src: none; }")).toEqual(["@font-face"]);
  });

  it("the scan accepts tokens, keywords, 0, 1 and 100%", () => {
    const allowed = `
      /* a comment may say 44px or #fff */
      .a:hover, .b::before { color: var(--color-text); background: transparent; }
      .a { width: 100%; margin: 0; flex: 1; opacity: 0.5; white-space: nowrap;
           padding: var(--space-2) var(--space-0-5); font-family: var(--font-mono); font: inherit;
           border: var(--border-width) solid currentColor; grid-template-columns: 1fr auto;
           transition: opacity var(--motion-duration-fast) var(--motion-easing); }`;
    expect(styleViolations(allowed)).toEqual([]);
  });
});

describe("code other than generated files and tests", () => {
  const { names, formats } = configuredNames();
  const phases = phaseNames();

  it("states no size with a unit, and no format, provider, model or phase name", () => {
    const violations = codeFiles().flatMap((file) =>
      codeViolations(read(file), names, formats, phases).map((found) => `${file}: ${found}`),
    );
    expect(violations).toEqual([]);
  });

  it("is checked against the names the configuration and the contract's examples hold", () => {
    expect(formats.length).toBeGreaterThan(0);
    expect(names.length).toBeGreaterThan(0);
    expect(phases.length).toBeGreaterThan(0);
    // Nothing below [workspace] leaks in: the other tables are not the screen's.
    expect(names.join(" ")).not.toMatch(/success|failure|capped/);
  });

  it("the scan catches each kind of value", () => {
    const scan = (code: string): string[] => codeViolations(code, names, formats, phases);
    expect(scan('const width = "44px";')).toEqual(["size 44px"]);
    expect(scan("const hint = `up to 8,192 px`;")).toEqual(["size 8,192 px"]);
    expect(scan('const limit = "25 MB";')).toEqual(["size 25 MB"]);
    expect(scan('matchMedia("(min-width: 1024px)")')).toEqual(["size 1024px"]);
    expect(scan('const half = "50%";')).toEqual(["size 50%"]);
    expect(scan('const accept = "image/png";')).toEqual(["format name png"]);
    expect(scan(`const provider = "${names[0] ?? ""}";`)).not.toEqual([]);
    expect(scan('const provider = "OpenAI";')).toEqual(["provider or model name OpenAI"]);
    expect(scan(`const label = "${phases[0] ?? ""}";`)).toEqual([`phase name ${phases[0] ?? ""}`]);
  });

  it("the scan accepts 0, 1, 100%, a remainder, comments and the geometry of an icon", () => {
    const scan = (code: string): string[] => codeViolations(code, names, formats, phases);
    const allowed = `
      // a comment may say 44px or name a format such as PNG
      /* or 25 MB */
      const full = "100%"; const none = 0; const one = 1; const odd = count % 2; const even = 10 % 2;
      const megabyte = 1024 * 1024;
      const size = \`\${value} px\`;
      const icon = <svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14" /><polyline points="4 12 9 17 20 6" /></svg>;
      const address = "http://www.w3.org/2000/svg";`;
    expect(scan(allowed)).toEqual([]);
  });
});
