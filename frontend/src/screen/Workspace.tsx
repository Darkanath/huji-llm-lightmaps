import { useRef, useSyncExternalStore } from "react";

import { AccordionStep, type AccordionStepState } from "../design/components/AccordionStep/AccordionStep";
import { Button } from "../design/components/Button/Button";
import { Legend } from "../design/components/Legend/Legend";
import { Message } from "../design/components/Message/Message";
import { Progress } from "../design/components/Progress/Progress";
import type { Controller } from "../workspace/controller";
import type { SettingsState, Step, WorkspaceState } from "../workspace/state";
import { TopBar } from "./TopBar";
import styles from "./Workspace.module.css";

/*
 * The one screen (FR-001): the top bar; the map column with the map header, the map area,
 * the legend and the status area; and the panel with the four steps at the right. It
 * renders from the controller's state and calls the controller's methods, and holds no
 * state of its own.
 *
 * This is the shell. What each region holds is mounted in the slots below, one element
 * each, by the tasks that build them.
 */

// ---------------------------------------------------------------------------------------
// The slots. Each is one element of the layout; the task that builds the part replaces the
// slot with its component and passes it what it needs.
// ---------------------------------------------------------------------------------------

/** The map header (FR-008): file name, sizes, the two layer switches, the zoom controls. */
function MapHeaderSlot() {
  return null;
}

/** The drop zone, and the map once one is loaded. Rendered only with the settings loaded. */
function DropZoneSlot() {
  return null;
}

/** The status area's content: phase, progress, outcome, counts and the feed (FR-005). */
function StatusSlot() {
  return null;
}

/** The body of one step of the panel. */
function StepBodySlot(_props: { step: Step }) {
  return null;
}

// ---------------------------------------------------------------------------------------

/** The four steps, in order, with their names (FR-002). */
const STEPS: readonly { readonly step: Step; readonly title: string }[] = [
  { step: 1, title: "Map image" },
  { step: 2, title: "Grid" },
  { step: 3, title: "Model" },
  { step: 4, title: "Export" },
];

/** Why steps 2 to 4 cannot be opened while no map is loaded (FR-004). */
const NO_MAP_REASON = "Load a map first.";

function stepState(step: Step, workspace: WorkspaceState): AccordionStepState {
  if (step !== 1 && workspace.map === null) return "unavailable";
  return step === workspace.openStep ? "current" : "not_reached";
}

/** What stands in place of the drop zone until the settings are loaded (FR-066, FR-072). */
function SettingsNotice({ settings, onRetry }: { settings: SettingsState; onRetry: () => void }) {
  switch (settings.status) {
    case "loaded":
      return null;
    case "not_loaded":
    case "loading":
      return (
        <div className={styles.notice}>
          <Progress label="Loading settings" />
        </div>
      );
    case "failed":
      return (
        <div className={styles.notice}>
          <Message
            tone="error"
            title="The settings could not be loaded"
            announce="assertive"
            action={<Button onClick={onRetry}>Retry</Button>}
          >
            The backend did not answer, or its answer could not be read. Check that it is running, then try again.
          </Message>
        </div>
      );
    case "unsupported_version":
      return (
        <div className={styles.notice}>
          <Message tone="error" title="This backend cannot be used with this screen" announce="assertive">
            The screen works with version {settings.supported} of the backend contract. The backend reports version{" "}
            {settings.reported}.
          </Message>
        </div>
      );
  }
}

export type WorkspaceProps = {
  controller: Controller;
};

export function Workspace({ controller }: WorkspaceProps) {
  const { workspace } = useSyncExternalStore(controller.subscribe, controller.getState);
  const { settings } = workspace;
  const mapArea = useRef<HTMLElement>(null);

  const retry = () => {
    // The button is about to leave the page; focus stays where it was, on the map area.
    mapArea.current?.focus();
    void controller.retrySettings();
  };

  return (
    <div className={styles.page}>
      <TopBar
        settings={settings.status === "loaded" ? settings.settings : null}
        theme={workspace.theme}
        onThemeChange={controller.setTheme}
      />
      <div className={styles.columns}>
        <main className={styles.main}>
          <section className={styles.mapHeader} aria-labelledby="map-header-heading">
            <h2 id="map-header-heading" className="visually-hidden">
              Map details
            </h2>
            <MapHeaderSlot />
          </section>

          <section ref={mapArea} className={styles.mapArea} aria-labelledby="map-area-heading" tabIndex={-1}>
            <h2 id="map-area-heading" className="visually-hidden">
              Map
            </h2>
            <div className={styles.mapFrame} data-settings={settings.status}>
              {settings.status === "loaded" ? (
                <DropZoneSlot />
              ) : (
                <SettingsNotice settings={settings} onRetry={retry} />
              )}
            </div>
          </section>

          <section className={styles.legend} aria-labelledby="legend-heading">
            <h2 id="legend-heading" className="visually-hidden">
              Legend
            </h2>
            <Legend wallLabel="Walls" portalLabel="Portals" lightLabel="Light sources" />
          </section>

          <section className={styles.status} aria-labelledby="status-heading">
            <h2 id="status-heading" className="visually-hidden">
              Trace status
            </h2>
            <div className={styles.statusBox}>
              <StatusSlot />
            </div>
          </section>
        </main>

        <aside className={styles.panel} aria-labelledby="panel-heading">
          <h2 id="panel-heading" className="visually-hidden">
            Steps
          </h2>
          {STEPS.map(({ step, title }) => {
            const state = stepState(step, workspace);
            return (
              <AccordionStep
                key={step}
                number={step}
                title={title}
                state={state}
                unavailableReason={state === "unavailable" ? NO_MAP_REASON : undefined}
                open={step === workspace.openStep}
                // The controller has no way to open a step yet: the open step is the state's.
                onToggle={() => undefined}
              >
                <StepBodySlot step={step} />
              </AccordionStep>
            );
          })}
        </aside>
      </div>
    </div>
  );
}
