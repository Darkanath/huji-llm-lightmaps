import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Settings, Theme } from "../contract/generated/api";
import { TopBar } from "./TopBar";

// The top bar (FR-006, FR-007, FR-011): one indicator per provider, exactly as the settings
// list them, each saying in words whether its key is set (User Story 6, acceptance 2); the
// Simulated marker; the theme switch, which is the only control (acceptance 7). The providers
// here are this test's own: the bar has none.

const settings = (changes: Partial<Settings> = {}): Settings => ({
  contract_version: "1.0.0",
  simulated: false,
  accepted_formats: [{ id: "f1", label: "F1", media_type: "image/f1", extensions: [".f1"] }],
  max_image_dimension_px: 8192,
  max_file_size_bytes: 20971520,
  max_columns: 200,
  suggestion_count: 4,
  max_zoom_percent: 800,
  default_theme: "dark",
  default_show_tool_calls: true,
  providers: [
    { id: "second-house", name: "Second House", key_present: true, models: [{ id: "sh-swift", name: "Swift" }] },
    { id: "third-house", name: "Third House", key_present: false, models: [{ id: "th-slow", name: "Slow" }] },
    { id: "first-house", name: "First House", key_present: true, models: [] },
  ],
  ...changes,
});

function setup(given: Settings | null = settings(), theme: Theme | null = "dark") {
  const onThemeChange = vi.fn<(theme: Theme) => void>();
  const view = render(<TopBar settings={given} theme={theme} onThemeChange={onThemeChange} />);
  return { ...view, onThemeChange, user: userEvent.setup() };
}

/** The top bar as it is below the layout's switch width: with the drawer's button. */
function setupWithDrawer(open: boolean, given: Settings | null = settings()) {
  const onThemeChange = vi.fn<(theme: Theme) => void>();
  const onToggle = vi.fn<() => void>();
  const view = render(
    <TopBar
      settings={given}
      theme="dark"
      onThemeChange={onThemeChange}
      drawer={{ open, panelId: "the-panel", onToggle }}
    />,
  );
  return { ...view, onThemeChange, onToggle, user: userEvent.setup() };
}

const indicators = (): HTMLElement[] =>
  within(screen.getByRole("list", { name: "Provider keys" })).getAllByRole("listitem");

afterEach(() => {
  document.documentElement.removeAttribute("data-theme");
});

describe("TopBar", () => {
  describe("the provider indicators (FR-006)", () => {
    it("shows one per provider, by the names and in the order received", () => {
      setup();
      expect(indicators().map((item) => item.textContent)).toEqual([
        "Second House · key set",
        "Third House · no key",
        "First House · key set",
      ]);
    });

    it("says \"no key\" in words for a provider without one, and with a mark of another shape", () => {
      setup();
      const [withKey, without] = indicators();
      expect(without?.textContent).toContain("no key");
      expect(without?.textContent).not.toContain("key set");
      // Not by colour alone: the words differ, and so does the shape beside them.
      expect(without?.querySelector("[data-shape]")?.getAttribute("data-shape")).toBe("dash");
      expect(withKey?.querySelector("[data-shape]")?.getAttribute("data-shape")).toBe("check");
      expect(without?.querySelector("[data-state]")?.getAttribute("data-state")).toBe("not-ok");
    });

    it("follows the settings: other providers, another order, other keys", () => {
      setup(
        settings({
          providers: [
            { id: "z", name: "Zed", key_present: false, models: [] },
            { id: "y", name: "Why", key_present: false, models: [] },
          ],
        }),
      );
      expect(indicators().map((item) => item.textContent)).toEqual(["Zed · no key", "Why · no key"]);
    });

    it("shows none until the settings are there", () => {
      setup(null);
      expect(screen.queryByRole("list", { name: "Provider keys" })).toBeNull();
    });

    it("is text, not a control: nothing of it can be focused or pressed", () => {
      setup();
      const list = screen.getByRole("list", { name: "Provider keys" });
      expect(list.querySelectorAll("button, a, input, select, textarea, [tabindex]")).toHaveLength(0);
    });
  });

  describe("nothing asks for a key or a budget (FR-007, FR-091)", () => {
    it("holds one control, the theme switch, and no field of any kind", () => {
      const { container } = setup();
      expect(container.querySelectorAll("input:not([type=checkbox]), select, textarea, a")).toHaveLength(0);
      const controls = [...container.querySelectorAll<HTMLElement>("button, input, [role=switch], [tabindex]")];
      expect(new Set(controls.map((control) => control.closest("label") ?? control)).size).toBe(1);
      expect(screen.getByRole("switch", { name: "Dark theme" })).not.toBeNull();
    });

    it("says nothing of a budget, a cap or of entering a key", () => {
      const { container } = setup();
      expect(container.textContent).not.toMatch(/budget|cap\b|enter|api key|\$/i);
    });
  });

  describe("the Simulated marker (FR-011)", () => {
    it("is shown while the backend says it is simulated, and not otherwise", () => {
      const { unmount } = setup(settings({ simulated: true }));
      expect(screen.getByText("Simulated")).not.toBeNull();
      unmount();
      setup(settings({ simulated: false }));
      expect(screen.queryByText("Simulated")).toBeNull();
    });
  });

  describe("the theme switch", () => {
    it("shows the theme of the state and reports the other when pressed", async () => {
      const { user, onThemeChange } = setup(settings(), "dark");
      const theme = screen.getByRole("switch", { name: "Dark theme" });
      expect(theme.getAttribute("aria-checked") ?? String((theme as HTMLInputElement).checked)).toBe("true");
      await user.click(theme);
      expect(onThemeChange).toHaveBeenCalledExactlyOnceWith("light");
    });

    it("reports dark from light", async () => {
      const { user, onThemeChange } = setup(settings(), "light");
      await user.click(screen.getByRole("switch", { name: "Dark theme" }));
      expect(onThemeChange).toHaveBeenCalledExactlyOnceWith("dark");
    });

    it("shows what the page was served with until the theme is known", () => {
      document.documentElement.setAttribute("data-theme", "light");
      setup(null, null);
      const theme = screen.getByRole("switch", { name: "Dark theme" });
      expect(theme.getAttribute("aria-checked") ?? String((theme as HTMLInputElement).checked)).toBe("false");
    });
  });

  describe("the drawer's button (FR-095, FR-096)", () => {
    it("is not there when the panel is fixed beside the map", () => {
      setup();
      expect(screen.queryByRole("button")).toBeNull();
      expect(screen.getByRole("banner").hasAttribute("data-compact")).toBe(false);
    });

    it("names the panel it opens and says whether it is open", () => {
      const closed = setupWithDrawer(false);
      const button = screen.getByRole("button", { name: "Steps" });
      expect(button.getAttribute("aria-expanded")).toBe("false");
      expect(button.getAttribute("aria-controls")).toBe("the-panel");
      closed.unmount();
      setupWithDrawer(true);
      expect(screen.getByRole("button", { name: "Steps" }).getAttribute("aria-expanded")).toBe("true");
    });

    it("asks for the drawer to be opened or closed, by pointer and by keyboard", async () => {
      const { onToggle, user } = setupWithDrawer(false);
      const button = screen.getByRole("button", { name: "Steps" });
      await user.click(button);
      expect(onToggle).toHaveBeenCalledTimes(1);
      button.focus();
      await user.keyboard("{Enter}");
      expect(onToggle).toHaveBeenCalledTimes(2);
      await user.keyboard(" ");
      expect(onToggle).toHaveBeenCalledTimes(3);
    });

    it("comes last in the bar, after the theme switch", async () => {
      const { user } = setupWithDrawer(false);
      await user.tab();
      expect(document.activeElement).toBe(screen.getByRole("switch", { name: "Dark theme" }));
      await user.tab();
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "Steps" }));
    });

    it("is given to the caller through `drawerButtonRef`, to return focus to", () => {
      const ref = { current: null as HTMLButtonElement | null };
      render(
        <TopBar
          settings={settings()}
          theme="dark"
          onThemeChange={() => undefined}
          drawer={{ open: false, panelId: "the-panel", onToggle: () => undefined }}
          drawerButtonRef={ref}
        />,
      );
      expect(ref.current).toBe(screen.getByRole("button", { name: "Steps" }));
    });
  });

  describe("on one line below the layout's switch width", () => {
    it("is compact: each indicator shows its mark and its name, and still says its state", () => {
      setupWithDrawer(false);
      expect(screen.getByRole("banner").getAttribute("data-compact")).toBe("true");
      expect(indicators().map((item) => item.textContent)).toEqual([
        "Second House · key set",
        "Third House · no key",
        "First House · key set",
      ]);
      for (const item of indicators()) {
        expect(item.querySelector("[data-compact=true]")).not.toBeNull();
        expect(item.querySelector(".visually-hidden")?.textContent).toMatch(/^ · (key set|no key)$/);
      }
    });

    it("keeps the theme switch's name, with its words out of sight", async () => {
      const { onThemeChange, user } = setupWithDrawer(false);
      const theme = screen.getByRole<HTMLInputElement>("switch", { name: "Dark theme" });
      expect(theme.getAttribute("aria-label")).toBe("Dark theme");
      expect(screen.queryByText("Dark theme")).toBeNull();
      await user.click(theme);
      expect(onThemeChange).toHaveBeenCalledExactlyOnceWith("light");
    });

    it("shows beside the theme switch a moon while the theme is dark, so that its purpose is seen", () => {
      setupWithDrawer(false);
      const banner = screen.getByRole("banner");
      expect(banner.querySelector("[data-theme-icon]")?.getAttribute("data-theme-icon")).toBe("moon");
      expect(banner.querySelectorAll("[data-theme-icon]")).toHaveLength(1);
      // A picture only: the switch is still named by its words, and by nothing else.
      expect(banner.querySelector("[data-theme-icon]")?.closest("[aria-hidden=true]")).not.toBeNull();
      expect(screen.getByRole("switch").getAttribute("aria-label")).toBe("Dark theme");
    });

    it("beside a fixed panel shows no picture: the switch's words are in view", () => {
      setup();
      expect(screen.getByRole("banner").querySelector("[data-theme-icon]")).toBeNull();
    });

    it("shows a sun while the theme is light", () => {
      const onToggle = vi.fn<() => void>();
      render(
        <TopBar
          settings={settings()}
          theme="light"
          onThemeChange={() => undefined}
          drawer={{ open: false, panelId: "the-panel", onToggle }}
        />,
      );
      expect(screen.getByRole("banner").querySelector("[data-theme-icon]")?.getAttribute("data-theme-icon")).toBe("sun");
    });

    it("keeps the Simulated marker whole", () => {
      setupWithDrawer(false, settings({ simulated: true }));
      expect(screen.getByText("Simulated")).not.toBeNull();
    });

    it("beside a fixed panel the indicators and the theme switch say everything in view", () => {
      setup();
      for (const item of indicators()) expect(item.querySelector(".visually-hidden")).toBeNull();
      expect(screen.getByText("Dark theme")).not.toBeNull();
    });
  });
});
