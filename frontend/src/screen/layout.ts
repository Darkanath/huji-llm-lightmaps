import { useState, useSyncExternalStore } from "react";

/*
 * Which of the two layouts the screen is in (FR-095): at or above the width of the token
 * the panel is fixed beside the map; below it the panel is a drawer. A media query cannot
 * use a custom property, so the token is read from the page once and the window is watched
 * through `matchMedia` (specs/002-ui-workspace/plan.md, "Other tokens").
 *
 * Only laptop width, 1280 px and wider, is supported and tested (constitution 2.0.0; spec
 * "Viewports"). The drawer below the switch width was built before that was decided and is
 * left here, working and untested: no test reaches it, and none is to be added.
 */

/** The token that states the width; its value is in design/tokens.css and nowhere else. */
const SWITCH_WIDTH_TOKEN = "--layout-switch-width";

/**
 * The question "is the window at least as wide as the token says", or null when it cannot
 * be asked: the page states no such width, or the browser has no `matchMedia`.
 */
function wideEnough(): MediaQueryList | null {
  if (typeof window.matchMedia !== "function") return null;
  const width = getComputedStyle(document.documentElement).getPropertyValue(SWITCH_WIDTH_TOKEN).trim();
  return width === "" ? null : window.matchMedia(`(min-width: ${width})`);
}

/**
 * True while the panel is a drawer. Where the width cannot be asked about, the panel is
 * fixed: everything is then in the page and in reach, at any width.
 */
export function useDrawerLayout(): boolean {
  // Asked once, and the same two functions for as long as the screen is there.
  const [layout] = useState(() => {
    const query = wideEnough();
    return {
      subscribe(changed: () => void): () => void {
        query?.addEventListener("change", changed);
        return () => query?.removeEventListener("change", changed);
      },
      isDrawer: (): boolean => query !== null && !query.matches,
    };
  });
  return useSyncExternalStore(layout.subscribe, layout.isDrawer);
}
