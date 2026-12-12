// The accessibility check of the end-to-end tests: axe on the page as it stands.
import { AxeBuilder } from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

// axe's package resolves its own copy of Playwright's types (a later patch version than the
// one the tests run on), so the two `Page` types differ in name only. At run time axe uses
// the page it is given and loads no browser of its own.
type AxePage = ConstructorParameters<typeof AxeBuilder>[0]["page"];

/**
 * Fails on any violation axe finds in the page's present state, of any severity. Call it
 * on every state a test reaches. No rule is turned off: a finding is fixed in the screen.
 */
export async function expectNoAxeViolations(page: Page): Promise<void> {
  const { violations } = await new AxeBuilder({ page: page as unknown as AxePage }).analyze();
  const found = violations.map(
    (violation) =>
      `${violation.id} (${violation.impact ?? "no impact given"}): ${violation.help}\n` +
      violation.nodes.map((node) => `    ${node.target.join(" ")}\n      ${node.failureSummary ?? ""}`).join("\n"),
  );
  expect(found, `axe violations at ${page.url()}`).toEqual([]);
}
