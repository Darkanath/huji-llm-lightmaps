// The end-to-end runner refuses to start beside the real backend (scripts/e2e.mjs). The
// tracer and the stand-in both hold the network name "backend", so with the tracer running
// some requests of the tests are answered by it: on 2026-12-14 that was shown to fail both
// tests of the rejected-upload scenario. The runner says so in one line and stops; it never
// stops the tracer itself.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it, vi } from "vitest";

import { REAL_BACKEND_RUNNING_NOTICE, refusedBesideRealBackend } from "../scripts/notice.mjs";
import { TRACER } from "../scripts/stack.mjs";

const COMPOSE = readFileSync(resolve(import.meta.dirname, "../../compose.yaml"), "utf8");

describe("the runner beside the real backend", () => {
  it("names the service of compose.yaml that is the real backend", () => {
    expect(TRACER).toBe("tracer");
    expect(COMPOSE).toMatch(new RegExp(`^  ${TRACER}:$`, "m"));
  });

  it("with the tracer running, says in one plain line that it must be stopped first, and refuses", () => {
    const log = vi.fn();
    expect(refusedBesideRealBackend({ running: true, health: "healthy" }, log)).toBe(true);
    expect(log.mock.calls).toEqual([[`e2e: ${REAL_BACKEND_RUNNING_NOTICE}`]]);
    expect(REAL_BACKEND_RUNNING_NOTICE).not.toContain("\n");
    expect(REAL_BACKEND_RUNNING_NOTICE).toMatch(/real backend/);
    expect(REAL_BACKEND_RUNNING_NOTICE).toMatch(/must be stopped first/);
    expect(REAL_BACKEND_RUNNING_NOTICE).toContain("docker compose stop tracer");
  });

  it("refuses a tracer that runs whatever its health check says", () => {
    for (const health of ["", "starting", "unhealthy"]) {
      expect(refusedBesideRealBackend({ running: true, health }, vi.fn())).toBe(true);
    }
  });

  it("with the tracer stopped or never created, says nothing and does not refuse", () => {
    const log = vi.fn();
    expect(refusedBesideRealBackend({ running: false, health: "" }, log)).toBe(false);
    expect(log).not.toHaveBeenCalled();
  });

  describe("in the runner", () => {
    const runner = readFileSync(resolve(import.meta.dirname, "../scripts/e2e.mjs"), "utf8");
    const main = runner.slice(runner.indexOf("async function main()"), runner.indexOf("// Interrupted"));
    const check = main.indexOf("refusedBesideRealBackend(serviceState(TRACER), console.error)");

    it("is asked before anything is printed, built or started", () => {
      expect(check).toBeGreaterThan(-1);
      for (const later of ["announce(", "compose([", "recreateStandin(", "playwright("]) {
        expect(main.indexOf(later), later).toBeGreaterThan(check);
      }
    });

    it("ends the run with a failing exit code", () => {
      expect(main.slice(check)).toMatch(/^[^\n]*\)\s*process\.exit\(1\);/);
    });

    it("never stops, starts or removes the tracer", () => {
      const sources = ["e2e.mjs", "stack.mjs", "notice.mjs"].map((name) =>
        readFileSync(resolve(import.meta.dirname, "../scripts", name), "utf8"),
      );
      for (const source of sources) {
        // The only uses of the name: its declaration, and asking for its state.
        const uses = source.split("\n").filter((line) => /\bTRACER\b/.test(line) && !line.trim().startsWith("import"));
        for (const line of uses) expect(line).toMatch(/export const TRACER = |serviceState\(TRACER\)/);
      }
    });
  });
});
