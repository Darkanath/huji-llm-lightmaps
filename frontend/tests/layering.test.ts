// @vitest-environment node
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join, posix, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

// Imports point one way (specs/002-ui-workspace/plan.md, "Structure Decision"):
//
//   "screen uses workspace, trace, grid, preferences, design and the contract's types;
//    workspace/controller.ts is the only module that uses contract/client.ts; grid,
//    trace/machine.ts and workspace/state.ts import nothing that touches the browser."
//
// and from the source tree of the same plan: contract/client.ts is "the only code that
// knows an address"; grid has "no imports from the app". The screen also names neither the
// simulated backend (SC-014) nor any of its scripts (FR-078).
//
// A folder that does not exist yet is simply not scanned.

const src = fileURLToPath(new URL("../src", import.meta.url));

// ---------------------------------------------------------------------------------------
// The rules, by folder of frontend/src
// ---------------------------------------------------------------------------------------

/** Which folders a folder may import from. One way only: nothing imports `screen`. */
const MAY_IMPORT: Record<string, string[]> = {
  design: ["design"], // the design system knows nothing of the application
  contract: ["contract"],
  grid: ["grid"], // "No imports from the app"
  trace: ["trace", "contract"],
  preferences: ["preferences", "contract"],
  workspace: ["workspace", "trace", "grid", "preferences", "contract"],
  screen: ["screen", "workspace", "trace", "grid", "preferences", "design", "contract"],
};

/** Files directly in src (main.tsx, gallery.tsx) mount the pages and may import any folder. */
const ROOT = "";

const CLIENT = "contract/client";
const CONTROLLER = "workspace/controller.ts";
const GENERATED = "contract/generated/";

/** Who may import the client: the controller, and the tests of the two modules. */
const mayUseClient = (file: string): boolean =>
  file === CONTROLLER || /^contract\/[^/]+\.test\.tsx?$/.test(file) || /^workspace\/controller\.test\.tsx?$/.test(file);

/** Pure modules: nothing they import, directly or through another module, touches the browser. */
const isPure = (file: string): boolean =>
  !isTest(file) && (file.startsWith("grid/") || file === "trace/machine.ts" || file === "workspace/state.ts");

const BROWSER_GLOBALS =
  /(?<![\w.$])(?:window|document|localStorage|sessionStorage|navigator|EventSource|XMLHttpRequest|matchMedia|requestAnimationFrame|fetch)(?![\w$])/g;

/** The words that would mean the screen knows what answers it. */
const FORBIDDEN_WORDS = /standin|stand-in|scenario/gi;

/** What an address looks like. XML namespaces are identifiers, not addresses. */
const ADDRESS = /https?:\/\/(?!www\.w3\.org\/)[^\s"'`]*|(?<![\w.])\/api\b[^\s"'`]*|\blocalhost\b|\bnew\s+EventSource\b|(?<![\w.$])fetch\s*\(/g;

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

const sourceFiles = (): string[] =>
  walk(src)
    .map((path) => relative(src, path).split(sep).join("/"))
    .sort();
const read = (file: string): string => readFileSync(join(src, file), "utf8");
const isCode = (file: string): boolean => /\.(?:tsx?|jsx?|mjs)$/.test(file) && !file.endsWith(".d.ts");
const isTest = (file: string): boolean => /\.test\.tsx?$/.test(file);
const folderOf = (file: string): string => (file.includes("/") ? (file.split("/")[0] ?? ROOT) : ROOT);

const withoutComments = (text: string): string =>
  text.replace(/\/\*[\s\S]*?\*\//g, " ").replace(/(^|\s)\/\/.*$/gm, "$1");

interface Import {
  /** As written. */
  specifier: string;
  /** Path from src without extension when the import is relative and stays inside src. */
  target: string | null;
  /** A package, or a node module. */
  bare: boolean;
  /** `import type`, or every name marked `type`: erased when the code is built. */
  typeOnly: boolean;
}

function importsOf(file: string, code: string): Import[] {
  const text = withoutComments(code);
  const found: { specifier: string; typeOnly: boolean }[] = [];
  for (const match of text.matchAll(/(?:^|[\n;])\s*(?:import|export)\s+(type\s+)?([^"';]*?)\s*from\s*["']([^"']+)["']/g)) {
    const [, typeKeyword, clause = "", specifier = ""] = match;
    const names = /^\{([\s\S]*)\}$/.exec(clause.trim())?.[1];
    const everyNameIsType =
      names !== undefined &&
      names
        .split(",")
        .map((part) => part.trim())
        .filter((part) => part !== "")
        .every((part) => part.startsWith("type "));
    found.push({ specifier, typeOnly: typeKeyword !== undefined || everyNameIsType });
  }
  for (const match of text.matchAll(/(?:^|[\n;])\s*import\s*["']([^"']+)["']/g)) {
    found.push({ specifier: match[1] ?? "", typeOnly: false });
  }
  for (const match of text.matchAll(/\bimport\(\s*["']([^"']+)["']\s*\)/g)) {
    found.push({ specifier: match[1] ?? "", typeOnly: false });
  }
  return found.map(({ specifier, typeOnly }) => {
    const bare = !specifier.startsWith(".");
    const resolved = bare ? null : posix.normalize(posix.join(dirname(file), specifier));
    const target = resolved === null || resolved.startsWith("..") ? null : resolved;
    return { specifier, target, bare, typeOnly };
  });
}

const stem = (path: string): string => path.replace(/\.(?:tsx?|jsx?|mjs)$/, "");
const isClient = (target: string | null): boolean => target !== null && stem(target) === CLIENT;

/** The source file an import resolves to, if it is code inside src. */
function fileOf(target: string, files: string[]): string | undefined {
  return files.find((file) => isCode(file) && (file === target || stem(file) === target || stem(file) === `${target}/index`));
}

// ---------------------------------------------------------------------------------------
// The checks, as functions of the files so they can be shown to catch a violation
// ---------------------------------------------------------------------------------------

type Files = Record<string, string>;

function folderViolations(files: Files): string[] {
  const found: string[] = [];
  for (const [file, code] of Object.entries(files)) {
    if (!isCode(file)) continue;
    const folder = folderOf(file);
    if (folder === ROOT) continue;
    const allowed = MAY_IMPORT[folder];
    if (allowed === undefined) {
      found.push(`${file}: the folder "${folder}" has no rule; add one to MAY_IMPORT from the plan`);
      continue;
    }
    for (const { specifier, target } of importsOf(file, code)) {
      if (target === null) continue;
      const to = folderOf(target);
      if (to === ROOT) found.push(`${file} imports ${specifier}: a page, not a module`);
      else if (!allowed.includes(to)) found.push(`${file} imports ${specifier}: ${folder} may not use ${to}`);
    }
  }
  return found;
}

function clientViolations(files: Files): string[] {
  const found: string[] = [];
  for (const [file, code] of Object.entries(files)) {
    if (!isCode(file)) continue;
    for (const { specifier, target, typeOnly } of importsOf(file, code)) {
      if (isClient(target) && !mayUseClient(file)) {
        found.push(`${file} imports ${specifier}: only ${CONTROLLER} uses the client`);
      }
      // "screen uses … the contract's types": types only, which leave no code behind.
      if (folderOf(file) === "screen" && target !== null && folderOf(target) === "contract" && !typeOnly) {
        found.push(`${file} imports ${specifier}: the screen uses only the types of the contract`);
      }
    }
  }
  return found;
}

function addressViolations(files: Files): string[] {
  const found: string[] = [];
  for (const [file, code] of Object.entries(files)) {
    // Generated files are the contract itself; a test is not the screen.
    if (!isCode(file) || isTest(file) || file.startsWith(GENERATED) || stem(file) === CLIENT) continue;
    for (const match of withoutComments(code).matchAll(ADDRESS)) {
      found.push(`${file}: ${match[0].trim()} (only ${CLIENT}.ts knows an address)`);
    }
  }
  return found;
}

function purityViolations(files: Files): string[] {
  const found: string[] = [];
  const names = Object.keys(files);
  for (const start of names.filter(isPure)) {
    const seen = new Set<string>();
    const queue = [start];
    while (queue.length > 0) {
      const file = queue.shift() ?? "";
      if (seen.has(file)) continue;
      seen.add(file);
      const code = files[file] ?? "";
      const via = file === start ? start : `${start} (through ${file})`;
      // The generated validator is plain code, checked by its own test; it is not followed.
      if (file.startsWith(GENERATED)) continue;
      for (const match of withoutComments(code).matchAll(BROWSER_GLOBALS)) {
        found.push(`${via}: uses ${match[0]}`);
      }
      for (const { specifier, target, bare, typeOnly } of importsOf(file, code)) {
        if (typeOnly) continue;
        if (bare) found.push(`${via}: imports the package ${specifier}`);
        else if (/\.css$/.test(specifier)) found.push(`${via}: imports the style file ${specifier}`);
        else if (target !== null) {
          const next = fileOf(target, names);
          if (next !== undefined) queue.push(next);
        }
      }
    }
  }
  return [...new Set(found)];
}

function wordViolations(files: Files): string[] {
  return Object.entries(files).flatMap(([file, text]) =>
    [...new Set([...text.matchAll(FORBIDDEN_WORDS)].map((match) => match[0]))].map((word) => `${file}: "${word}"`),
  );
}

// ---------------------------------------------------------------------------------------

const allFiles = (): Files => Object.fromEntries(sourceFiles().map((file) => [file, read(file)]));

describe("imports in frontend/src point one way", () => {
  it("each folder imports only from the folders the plan allows", () => {
    expect(folderViolations(allFiles())).toEqual([]);
  });

  it("only workspace/controller.ts uses contract/client.ts, and the screen only the contract's types", () => {
    expect(clientViolations(allFiles())).toEqual([]);
  });

  it("only contract/client.ts knows an address", () => {
    expect(addressViolations(allFiles())).toEqual([]);
  });

  it("grid, trace/machine.ts and workspace/state.ts import nothing that touches the browser", () => {
    expect(purityViolations(allFiles())).toEqual([]);
  });

  it("no file names the simulated backend or a script of it", () => {
    expect(wordViolations(allFiles())).toEqual([]);
  });

  it("the source is found", () => {
    expect(sourceFiles()).toContain("main.tsx");
  });
});

describe("the checks catch a violation", () => {
  it("of the folder rules", () => {
    expect(folderViolations({ "design/components/Button/Button.tsx": 'import { x } from "../../../workspace/state";' })).toHaveLength(1);
    expect(folderViolations({ "grid/grid.ts": 'import type { Grid } from "../contract/generated/api";' })).toHaveLength(1);
    expect(folderViolations({ "trace/machine.ts": 'import { x } from "../workspace/state";' })).toHaveLength(1);
    expect(folderViolations({ "preferences/preferences.ts": 'import { x } from "../screen/TopBar";' })).toHaveLength(1);
    expect(folderViolations({ "workspace/state.ts": 'import { x } from "../screen/Workspace";' })).toHaveLength(1);
    expect(folderViolations({ "workspace/messages.ts": 'export { x } from "../design/components/Badge/Badge";' })).toHaveLength(1);
    expect(folderViolations({ "contract/client.ts": 'const m = await import("../workspace/controller");' })).toHaveLength(1);
    expect(folderViolations({ "screen/TopBar.tsx": 'import "../main";' })).toHaveLength(1);
    expect(folderViolations({ "helpers/x.ts": "export {};" })).toHaveLength(1);
  });

  it("of the client and contract rules", () => {
    expect(clientViolations({ "screen/Feed.tsx": 'import { client } from "../contract/client";' })).toHaveLength(2);
    expect(clientViolations({ "main.tsx": 'import { createClient } from "./contract/client";' })).toHaveLength(1);
    expect(clientViolations({ "workspace/state.ts": 'import type { Client } from "../contract/client";' })).toHaveLength(1);
    expect(clientViolations({ "screen/Feed.tsx": 'import { validateEvent } from "../contract/generated/validateEvent";' })).toHaveLength(1);
    expect(clientViolations({ "screen/Feed.tsx": 'import { type TraceEvent, version } from "../contract/generated/events";' })).toHaveLength(1);
  });

  it("of the address rule", () => {
    expect(addressViolations({ "workspace/controller.ts": 'const settings = "/api/v1/settings";' })).toHaveLength(1);
    expect(addressViolations({ "screen/DropZone.tsx": 'await fetch(url, { method: "PUT" });' })).toHaveLength(1);
    expect(addressViolations({ "workspace/controller.ts": "const stream = new EventSource(url);" })).toHaveLength(1);
    expect(addressViolations({ "screen/TopBar.tsx": 'const docs = "https://example.org/help";' })).toHaveLength(1);
  });

  it("of the purity rule, directly and through another module", () => {
    expect(purityViolations({ "grid/grid.ts": "export const w = window.innerWidth;" })).toHaveLength(1);
    expect(purityViolations({ "trace/machine.ts": 'import { useReducer } from "react";' })).toHaveLength(1);
    expect(purityViolations({ "workspace/state.ts": 'import "./state.css";' })).toHaveLength(1);
    expect(
      purityViolations({
        "workspace/state.ts": 'import { load } from "../preferences/preferences";',
        "preferences/preferences.ts": "export const load = () => localStorage.getItem(key);",
      }),
    ).toEqual(["workspace/state.ts (through preferences/preferences.ts): uses localStorage"]);
  });

  it("of the forbidden words, in any kind of file", () => {
    expect(wordViolations({ "screen/TopBar.tsx": "// shown with the Stand-In" })).toHaveLength(1);
    expect(wordViolations({ "screen/TopBar.module.css": "/* per scenario */" })).toHaveLength(1);
    expect(wordViolations({ "contract/generated/api.d.ts": "/** the standin */" })).toHaveLength(1);
  });

  it("and accept what the plan allows", () => {
    const allowed: Files = {
      "main.tsx": 'import "./design/tokens.css";\nimport { Workspace } from "./screen/Workspace";',
      "screen/Workspace.tsx": [
        'import { useReducer } from "react";',
        'import type { Settings } from "../contract/generated/api";',
        'import { type TraceEvent } from "../contract/generated/events";',
        'import { Button } from "../design/components/Button/Button";',
        'import { calculate } from "../grid/grid";',
        'import { readPreferences } from "../preferences/preferences";',
        'import { reduce } from "../trace/machine";',
        'import { createController } from "../workspace/controller";',
        'import styles from "./Workspace.module.css";',
        'const ns = "http://www.w3.org/2000/svg";',
      ].join("\n"),
      "workspace/controller.ts": [
        'import { createClient } from "../contract/client";',
        'import { validateEvent } from "../contract/generated/validateEvent";',
        'import { reduce } from "../trace/machine";',
        'import { workspaceReducer } from "./state";',
        "// a comment may mention fetch(url) or /api/v1",
      ].join("\n"),
      "workspace/controller.test.ts": 'import type { Client } from "../contract/client";',
      "workspace/state.ts": 'import type { Settings } from "../contract/generated/api";\nimport { calculate } from "../grid/grid";',
      "trace/machine.ts": 'import type { TraceEvent } from "../contract/generated/events";',
      "grid/grid.ts": "export const calculate = (columns: number): number => columns;",
      "grid/grid.test.ts": 'import { it } from "vitest";\nimport cases from "../../../contracts/workspace/v1/examples/grid-cases.json";',
      "contract/client.ts": 'import type { Settings } from "./generated/api";\nconst base = "/api/v1";\nfetch(base);',
      "contract/client.test.ts": 'import { createClient } from "./client";',
      "design/components/Button/Button.tsx": 'import styles from "./Button.module.css";',
      "preferences/preferences.ts": "export const read = (storage: Storage) => storage.getItem(key);",
    };
    expect(folderViolations(allowed)).toEqual([]);
    expect(clientViolations(allowed)).toEqual([]);
    expect(addressViolations(allowed)).toEqual([]);
    expect(purityViolations(allowed)).toEqual([]);
    expect(wordViolations(allowed)).toEqual([]);
  });
});
