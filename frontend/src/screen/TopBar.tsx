import type { Ref } from "react";

import type { Settings, Theme } from "../contract/generated/api";
import { Badge } from "../design/components/Badge/Badge";
import { Button } from "../design/components/Button/Button";
import { StatusIndicator } from "../design/components/StatusIndicator/StatusIndicator";
import { Switch } from "../design/components/Switch/Switch";
import styles from "./TopBar.module.css";

/*
 * The top bar (FR-006, FR-011): the application name; the Simulated marker while the
 * backend says it is simulated; one indicator per provider, as the settings list them; and
 * the theme switch. Nothing here asks for a key or a limit (FR-007): the indicators are
 * text, and the only control is the switch.
 *
 * Below the layout's switch width the panel is a drawer, and its button is here, last
 * (FR-095). The bar is then compact so that it stays on one line: each indicator shows its
 * mark and its name, and the theme switch its track; the words that are out of sight stay
 * the names assistive technology reads.
 */

/** The drawer, as its button needs it. */
export type TopBarDrawer = {
  /** Whether the drawer is open: the button's `aria-expanded`. */
  open: boolean;
  /** The id of the panel the button opens and closes. */
  panelId: string;
  /** The button was pressed. */
  onToggle: () => void;
};

export type TopBarProps = {
  /** The loaded settings, or null until there are any: no marker and no indicator then. */
  settings: Settings | null;
  /** The theme of the state; null until it is known. */
  theme: Theme | null;
  onThemeChange: (theme: Theme) => void;
  /** Set while the panel is a drawer; left out, the panel is fixed and the bar has no button. */
  drawer?: TopBarDrawer | undefined;
  /** The drawer's button, for the caller to return the focus to when the drawer closes. */
  drawerButtonRef?: Ref<HTMLButtonElement> | undefined;
};

/** The panel at the right of the screen, as a picture: the frame, and the panel's edge. */
const PANEL_ICON = "M3.5 4.5h13v11h-13zM12 4.5v11";

/**
 * The appearance the page was served with (index.html), which is what is on the screen
 * until the theme is known. Read from the document, so the switch never disagrees with
 * what is seen.
 */
function servedTheme(): Theme {
  return document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
}

export function TopBar({ settings, theme, onThemeChange, drawer, drawerButtonRef }: TopBarProps) {
  const shown = theme ?? servedTheme();
  const compact = drawer !== undefined;

  return (
    <header className={styles.bar} data-compact={compact ? "true" : undefined}>
      <h1 className={styles.name}>VTT Lightmap Tracer</h1>
      <div className={styles.side}>
        {settings?.simulated === true ? (
          <Badge tone="info" icon>
            Simulated
          </Badge>
        ) : null}
        {settings === null ? null : (
          <ul className={styles.providers} aria-label="Provider keys">
            {settings.providers.map((provider) => (
              <li key={provider.id}>
                <StatusIndicator
                  name={provider.name}
                  ok={provider.key_present}
                  okText="key set"
                  notOkText="no key"
                  compact={compact}
                />
              </li>
            ))}
          </ul>
        )}
        <Switch
          label="Dark theme"
          checked={shown === "dark"}
          onChange={(dark) => onThemeChange(dark ? "dark" : "light")}
          labelHidden={compact}
        />
        {drawer === undefined ? null : (
          <Button
            ref={drawerButtonRef}
            iconOnly
            aria-label="Steps"
            aria-expanded={drawer.open}
            aria-controls={drawer.panelId}
            onClick={drawer.onToggle}
          >
            <svg
              viewBox="0 0 20 20"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinejoin="round"
              aria-hidden="true"
              focusable="false"
            >
              <path d={PANEL_ICON} />
            </svg>
          </Button>
        )}
      </div>
    </header>
  );
}
