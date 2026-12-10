import type { Settings, Theme } from "../contract/generated/api";
import { Badge } from "../design/components/Badge/Badge";
import { StatusIndicator } from "../design/components/StatusIndicator/StatusIndicator";
import { Switch } from "../design/components/Switch/Switch";
import styles from "./TopBar.module.css";

/*
 * The top bar (FR-006, FR-011): the application name; the Simulated marker while the
 * backend says it is simulated; one indicator per provider, as the settings list them; and
 * the theme switch. Nothing here asks for a key or a limit (FR-007): the indicators are
 * text, and the only control is the switch.
 */

export type TopBarProps = {
  /** The loaded settings, or null until there are any: no marker and no indicator then. */
  settings: Settings | null;
  /** The theme of the state; null until it is known. */
  theme: Theme | null;
  onThemeChange: (theme: Theme) => void;
};

/**
 * The appearance the page was served with (index.html), which is what is on the screen
 * until the theme is known. Read from the document, so the switch never disagrees with
 * what is seen.
 */
function servedTheme(): Theme {
  return document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
}

export function TopBar({ settings, theme, onThemeChange }: TopBarProps) {
  const shown = theme ?? servedTheme();

  return (
    <header className={styles.bar}>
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
                <StatusIndicator name={provider.name} ok={provider.key_present} okText="key set" notOkText="no key" />
              </li>
            ))}
          </ul>
        )}
        <Switch
          label="Dark theme"
          checked={shown === "dark"}
          onChange={(dark) => onThemeChange(dark ? "dark" : "light")}
        />
      </div>
    </header>
  );
}
