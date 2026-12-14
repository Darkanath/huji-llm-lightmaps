import {
  Fragment,
  useEffect,
  useId,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";

import { AccordionStep, type AccordionStepState } from "../design/components/AccordionStep/AccordionStep";
import { Button } from "../design/components/Button/Button";
import { ConfirmDialog } from "../design/components/ConfirmDialog/ConfirmDialog";
import { Legend } from "../design/components/Legend/Legend";
import { Message } from "../design/components/Message/Message";
import { Progress } from "../design/components/Progress/Progress";
import { Switch } from "../design/components/Switch/Switch";
import { calculateGrid, parseColumns, type UsableGrid } from "../grid/grid";
import { isEnded, isRunning, shownCounts, type TraceState } from "../trace/machine";
import type { Controller } from "../workspace/controller";
import {
  gridLockedMessage,
  mapLockedMessage,
  notAFileMessage,
  problemMessage,
  tooManyFilesMessage,
  tracingIdleMessage,
} from "../workspace/messages";
import {
  exportState,
  incompleteCause,
  startTraceAvailability,
  type PendingConfirmation,
  type SettingsState,
  type Step,
  type WorkspaceState,
} from "../workspace/state";
import { DropZone } from "./DropZone";
import { useDrawerLayout } from "./layout";
import { MapHeader, type MapHeaderZoom } from "./MapHeader";
import { GeometryLayer } from "./map/GeometryLayer";
import { GridLayer } from "./map/GridLayer";
import { MapView } from "./map/MapView";
import { canZoomIn, canZoomOut, shownView, zoomedIn, zoomedOut, type Size } from "./map/view";
import { Feed } from "./Feed";
import { StatusArea } from "./StatusArea";
import { ExportStep, exportStepSummary } from "./steps/ExportStep";
import { GridStep, gridStepSummary } from "./steps/GridStep";
import { MapStep, mapStepSummary } from "./steps/MapStep";
import { ModelStep, modelStepSummary } from "./steps/ModelStep";
import { TopBar } from "./TopBar";
import styles from "./Workspace.module.css";

/*
 * The one screen (FR-001): the top bar; the map column with the map header, the map area,
 * the legend and the status area; and the panel with the four steps at the right. It
 * renders from the controller's state and calls the controller's methods. The one thing it
 * keeps itself is what was last dropped on the map that could not be a map at all (several
 * files, or no file): nothing was sent, so the controller has nothing to know.
 *
 * Below the layout's switch width the panel is a drawer over the map column, opened and
 * closed by a button of the top bar and closed by Escape (FR-095, FR-096). Whether it is
 * open is the controller's state, which also opens and closes it by itself. The map column
 * stays in view and in reach beneath it, since the grid is set while looking at the map;
 * pressing the column or moving the focus into it closes the drawer, so the focus is never
 * beneath it. Closed, the panel takes no focus and no pointer. Opened, the drawer takes
 * the focus on the header of the open step; closed, it returns the focus to its button,
 * unless the user has already put it somewhere else.
 */

/**
 * The four steps of which one is open at a time, in order, with their names (FR-002).
 * Export is step 5: Tracing, step 4, comes before it (feature 004, FR-056).
 */
const STEPS: readonly { readonly step: Step; readonly title: string }[] = [
  { step: 1, title: "Map image" },
  { step: 2, title: "Grid" },
  { step: 3, title: "Model" },
  { step: 5, title: "Export" },
];

/**
 * Step 4, Tracing: the model's thinking, line by line (FR-002). It comes after Model and
 * before Export (feature 004, FR-056), and is open beside the accordion, not in it: Cancel
 * trace is in the Model step, and the feed is watched while that step is open.
 */
const TRACING = { step: 4, title: "Tracing" } as const;

/** Why steps 2 to 5 cannot be opened while no map is loaded (FR-004). */
const NO_MAP_REASON = "Load a map first.";

/**
 * Whether what the step is for has been done: a map loaded, a grid confirmed, a trace
 * completed, its result downloaded.
 */
function isDone(step: Step, workspace: WorkspaceState, trace: TraceState): boolean {
  if (step === 1) return workspace.map !== null;
  if (step === 2) return workspace.grid !== null;
  if (step === 3) return trace.status === "completed";
  return workspace.downloaded;
}

/**
 * The state the step's number shows. "Current" is the first step that is not done, whichever
 * step is open: opening a step to look at it does not change how far the work has come.
 */
function stepState(step: Step, workspace: WorkspaceState, trace: TraceState): AccordionStepState {
  if (step !== 1 && workspace.map === null) return "unavailable";
  if (isDone(step, workspace, trace)) return "done";
  const current = STEPS.find((candidate) => !isDone(candidate.step, workspace, trace))?.step;
  return step === current ? "current" : "not_reached";
}

/** The state the Tracing step's number shows: unavailable without a map, current while a trace runs, done once it has ended. */
function tracingState(workspace: WorkspaceState, trace: TraceState): AccordionStepState {
  if (workspace.map === null) return "unavailable";
  if (isRunning(trace)) return "current";
  return isEnded(trace) ? "done" : "not_reached";
}

/**
 * The grid drawn over the map and stated in the map header. Before confirmation it is what
 * the grid rule gives for the text of the columns field on the original image, so it
 * follows the field on every change (FR-029), with the strip a crop would remove. Once
 * confirmed it is the backend's grid over the working image, where nothing is left over.
 * Null while the field gives no usable grid.
 */
function shownGrid(workspace: WorkspaceState): UsableGrid | null {
  const { map, grid, settings } = workspace;
  if (grid !== null) {
    return {
      usable: true,
      columns: grid.columns,
      rows: grid.rows,
      cell_size_px: grid.cell_size_px,
      crop_right_px: 0,
      crop_bottom_px: 0,
      exact: true,
    };
  }
  if (map === null || settings.status !== "loaded") return null;
  const maxColumns = settings.settings.max_columns;
  const parsed = parseColumns(workspace.columnsInput, maxColumns);
  if (parsed.kind !== "columns") return null;
  const calculated = calculateGrid(map.details.width_px, map.details.height_px, parsed.columns, maxColumns);
  return calculated.usable ? calculated : null;
}

/** A drop on the map that cannot be a map: several files (with how many), or no file. */
interface InvalidDrop {
  readonly problem: "too_many_files" | "not_a_file";
  readonly count: number;
}

/**
 * What is said beside the map about a file given there (FR-066): a drop that cannot be a
 * map; and, while the Map step is closed, that a file is being sent or why it was refused.
 * With the step open the step says the last two itself, so they are said once.
 */
function MapNotice({ workspace, invalidDrop }: { workspace: WorkspaceState; invalidDrop: InvalidDrop | null }) {
  const { map, upload } = workspace;
  if (invalidDrop !== null) {
    return (
      <Message tone="error" title="Exactly one image is needed" announce="assertive">
        {invalidDrop.problem === "too_many_files" ? tooManyFilesMessage(invalidDrop.count) : notAFileMessage()}
      </Message>
    );
  }
  if (map === null || workspace.openStep === 1) return null;
  if (upload.status === "sending") return <Progress label={`Sending “${upload.fileName}”`} />;
  if (upload.status === "rejected") {
    return (
      <Message tone="error" title="The image was not replaced" announce="assertive">
        {problemMessage(upload.problem, { fileName: upload.fileName })} {map.details.file_name} is still loaded.
      </Message>
    );
  }
  return null;
}

/** The words of a confirmation (FR-018, FR-033, FR-052): what is asked, and the two answers. */
interface ConfirmationWords {
  readonly title: string;
  readonly text: string;
  readonly confirmLabel: string;
  readonly cancelLabel: string;
}

/** What every confirmation is about: the one thing that would be lost (FR-052). */
const NOT_DOWNLOADED = "The traced result has not been downloaded.";

/** Nothing is asked: the dialog is closed, and says nothing. */
const NO_QUESTION: ConfirmationWords = { title: "", text: "", confirmLabel: "", cancelLabel: "" };

function confirmationWords(pending: PendingConfirmation | null): ConfirmationWords {
  if (pending === null) return NO_QUESTION;
  switch (pending.action) {
    case "replace_map":
      return {
        title: "Replace the map?",
        text: `${NOT_DOWNLOADED} Loading “${pending.file.name}” replaces the map and clears its grid, the traced walls, portals and light sources, and the thinking feed.`,
        confirmLabel: "Replace the map",
        cancelLabel: "Keep this map",
      };
    case "change_grid":
      return {
        title: "Change the grid?",
        text: `${NOT_DOWNLOADED} Changing the grid clears the traced walls, portals and light sources, and the thinking feed.`,
        confirmLabel: "Change the grid",
        cancelLabel: "Keep this grid",
      };
    case "start_trace":
      return {
        title: "Start a new trace?",
        text: `${NOT_DOWNLOADED} A new trace replaces the traced walls, portals and light sources, and the thinking feed.`,
        confirmLabel: "Start a new trace",
        cancelLabel: "Keep this result",
      };
  }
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
  const { workspace, trace } = useSyncExternalStore(controller.subscribe, controller.getState);
  const { settings, map, grid, openStep } = workspace;
  const mapArea = useRef<HTMLElement>(null);
  /** The header of each step, by its number, for moving focus to the one that opened. */
  const stepHeaders = useRef(new Map<Step, HTMLButtonElement>());
  const [invalidDrop, setInvalidDrop] = useState<InvalidDrop | null>(null);
  /** The size of the map area on the screen, as the map measures it; null until it has. */
  const [mapAreaSize, setMapAreaSize] = useState<Size | null>(null);
  const panelId = useId();
  const drawerButton = useRef<HTMLButtonElement>(null);
  const panelElement = useRef<HTMLElement>(null);
  const mapColumn = useRef<HTMLElement>(null);
  const drawerLayout = useDrawerLayout();
  /** The drawer is on the screen: the layout has one, and the state says it is open. */
  const drawerShown = drawerLayout && workspace.drawerOpen;
  /** Whether it was on the screen at the last look, to tell an opening from a closing. */
  const drawerWasShown = useRef(drawerShown);
  const asking = workspace.pendingConfirmation !== null;

  // A new map takes away the control the file was chosen with (the drop zone's button, or
  // Replace image as its step closes), and a confirmed grid takes away Confirm grid as its
  // step closes. Focus is then put on the header of the step that opened; focus that is on
  // something still in the page stays there.
  useEffect(() => {
    if (map === null) return;
    const active = document.activeElement;
    if (active !== null && active !== document.body) return;
    stepHeaders.current.get(openStep)?.focus();
  }, [map, openStep]);

  // The drawer takes the focus when it opens and gives it to its button when it closes
  // (FR-096), whoever opened or closed it. Closed because the user went to the map column
  // or the top bar, the focus is theirs and stays. A change of layout moves nothing.
  useEffect(() => {
    const was = drawerWasShown.current;
    drawerWasShown.current = drawerShown;
    if (!drawerLayout || was === drawerShown) return;
    if (drawerShown) {
      // Not scrolled to: the drawer is still beyond the edge it slides in from, and the
      // browser would move the whole screen sideways to bring the header into view.
      stepHeaders.current.get(openStep)?.focus({ preventScroll: true });
      return;
    }
    const active = document.activeElement;
    const lost = active === null || active === document.body;
    if (lost || panelElement.current?.contains(active) === true) drawerButton.current?.focus();
  }, [drawerLayout, drawerShown, openStep]);

  // The map column was pressed, or took the focus: the open drawer gets out of its way.
  // The column is not a control, so it is listened to here and given no handler of its own.
  useEffect(() => {
    const column = mapColumn.current;
    if (!drawerShown || column === null) return;
    const leave = () => controller.setDrawerOpen(false);
    column.addEventListener("pointerdown", leave);
    column.addEventListener("focusin", leave);
    return () => {
      column.removeEventListener("pointerdown", leave);
      column.removeEventListener("focusin", leave);
    };
  }, [drawerShown, controller]);

  // Escape closes the open drawer (FR-096). One that answers a confirmation is the dialog's.
  useEffect(() => {
    if (!drawerShown || asking) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !event.defaultPrevented) controller.setDrawerOpen(false);
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [drawerShown, asking, controller]);

  const retry = () => {
    // The button is about to leave the page; focus stays where it was, on the map area.
    mapArea.current?.focus();
    void controller.retrySettings();
  };

  /** A file from any of the three places. What was said about the last drop is over. */
  const loadMap = (file: File) => {
    setInvalidDrop(null);
    void controller.loadMap(file);
  };
  /** The file the screen already holds, sent once more: the backend no longer has the map. */
  const loadMapAgain = () => {
    setInvalidDrop(null);
    void controller.loadMapAgain();
  };

  // The one sentence the Map step and the map area both give (FR-019).
  const running = isRunning(trace);
  const lockedReason = running ? mapLockedMessage() : undefined;
  const overlay = shownGrid(workspace);
  const question = confirmationWords(workspace.pendingConfirmation);

  // The zoom (FR-009). The image is the part of the map that is shown: the working size
  // once a crop is confirmed. The largest zoom is the settings'; the limits for this image
  // in this area are view.ts's, the same ones the map applies when it draws.
  const shownImage: Size | null =
    map === null
      ? null
      : {
          width: grid?.working_width_px ?? map.details.width_px,
          height: grid?.working_height_px ?? map.details.height_px,
        };
  const maxZoomPercent = settings.status === "loaded" ? settings.settings.max_zoom_percent : 0;
  // No map, no area: the map that reported the size is gone.
  const zoomArea = map === null ? null : mapAreaSize;
  const shown = shownImage === null ? null : shownView(workspace.view, shownImage, zoomArea, maxZoomPercent);
  const zoom: MapHeaderZoom | undefined =
    shownImage === null
      ? undefined
      : {
          percent: shown?.zoomPercent ?? null,
          fitted: shown?.fitted ?? true,
          canZoomIn: canZoomIn(shown, shownImage, zoomArea, maxZoomPercent),
          canZoomOut: canZoomOut(shown),
          onZoomIn: () => {
            if (shown !== null && zoomArea !== null) {
              controller.setView(zoomedIn(shown, shownImage, zoomArea, maxZoomPercent));
            }
          },
          onZoomOut: () => {
            if (shown !== null && zoomArea !== null) {
              controller.setView(zoomedOut(shown, shownImage, zoomArea, maxZoomPercent));
            }
          },
          onFit: () => controller.setView({ mode: "fit" }),
        };

  const tracingStep = (
    <AccordionStep
      number={TRACING.step}
      title={TRACING.title}
      state={tracingState(workspace, trace)}
      unavailableReason={workspace.map === null ? NO_MAP_REASON : undefined}
      open={workspace.tracingOpen}
      // Beside the accordion: opening or closing it leaves the open step as it is.
      onToggle={controller.toggleTracing}
    >
      {trace.status === "idle" ? (
        <p className={styles.tracingIdle}>{tracingIdleMessage()}</p>
      ) : (
        <Feed
          entries={trace.feed}
          showToolCalls={workspace.showToolCalls ?? true}
        />
      )}
    </AccordionStep>
  );

  return (
    <div className={styles.page} data-layout={drawerLayout ? "drawer" : "fixed"}>
      <TopBar
        settings={settings.status === "loaded" ? settings.settings : null}
        theme={workspace.theme}
        onThemeChange={controller.setTheme}
        drawer={
          drawerLayout
            ? {
                open: workspace.drawerOpen,
                panelId,
                onToggle: () => controller.setDrawerOpen(!workspace.drawerOpen),
              }
            : undefined
        }
        drawerButtonRef={drawerButton}
      />
      <div className={styles.columns}>
        <main ref={mapColumn} className={styles.main}>
          <section className={styles.mapHeader} aria-labelledby="map-header-heading">
            <h2 id="map-header-heading" className="visually-hidden">
              Map details
            </h2>
            {map === null ? null : (
              <MapHeader
                fileName={map.details.file_name}
                // The cropped size once a crop is confirmed (FR-027); until then the original's.
                width={grid?.working_width_px ?? map.details.width_px}
                height={grid?.working_height_px ?? map.details.height_px}
                grid={overlay}
                gridShown={workspace.layers.grid}
                onGridShownChange={(gridShown) => controller.setLayer("grid", gridShown)}
                zoom={zoom}
              >
                <Switch
                  label="Traced geometry"
                  checked={workspace.layers.geometry}
                  onChange={(geometryShown) => controller.setLayer("geometry", geometryShown)}
                />
              </MapHeader>
            )}
          </section>

          <section ref={mapArea} className={styles.mapArea} aria-labelledby="map-area-heading" tabIndex={-1}>
            <h2 id="map-area-heading" className="visually-hidden">
              Map
            </h2>
            <div className={styles.mapFrame} data-settings={settings.status}>
              {settings.status !== "loaded" ? (
                <SettingsNotice settings={settings} onRetry={retry} />
              ) : map === null ? (
                <DropZone settings={settings.settings} upload={workspace.upload} onFile={loadMap} />
              ) : (
                <MapView
                  imageUrl={map.objectUrl}
                  width={map.details.width_px}
                  height={map.details.height_px}
                  visibleWidth={grid?.working_width_px}
                  visibleHeight={grid?.working_height_px}
                  label={map.details.file_name}
                  onFile={loadMap}
                  onInvalidDrop={(problem, count) => setInvalidDrop({ problem, count })}
                  lockedReason={lockedReason}
                  view={workspace.view}
                  maxZoomPercent={maxZoomPercent}
                  onViewChange={controller.setView}
                  onAreaChange={setMapAreaSize}
                >
                  <GridLayer grid={overlay} visible={workspace.layers.grid} />
                  {/* Above the grid. Items are in cells of the confirmed grid (FR-045). */}
                  {trace.status === "idle" || grid === null ? null : (
                    <GeometryLayer
                      walls={trace.walls}
                      portals={trace.portals}
                      lights={trace.lights}
                      cellSize={grid.cell_size_px}
                      visible={workspace.layers.geometry}
                    />
                  )}
                </MapView>
              )}
            </div>
            <div className={styles.mapNotice}>
              <MapNotice workspace={workspace} invalidDrop={map === null ? null : invalidDrop} />
            </div>
          </section>

          <section className={styles.legend} aria-labelledby="legend-heading">
            <h2 id="legend-heading" className="visually-hidden">
              Legend
            </h2>
            <Legend
              wallLabel="Walls"
              portalLabel="Portals"
              lightLabel="Light sources"
              provisionalLabel="Can still change"
            />
          </section>

          <section className={styles.status} aria-labelledby="status-heading">
            <h2 id="status-heading" className="visually-hidden">
              Trace status
            </h2>
            <div className={styles.statusBox}>
              <StatusArea trace={trace} />
            </div>
          </section>
        </main>

        <aside
          ref={panelElement}
          id={panelId}
          className={styles.panel}
          aria-labelledby="panel-heading"
          data-open={drawerLayout ? (workspace.drawerOpen ? "true" : "false") : undefined}
          inert={drawerLayout && !workspace.drawerOpen}
        >
          <h2 id="panel-heading" className="visually-hidden">
            Steps
          </h2>
          {STEPS.map(({ step, title }) => {
            const state = stepState(step, workspace, trace);
            return (
              <Fragment key={step}>
                {step === 5 ? tracingStep : null}
                <AccordionStep
                  ref={(header) => {
                    if (header === null) stepHeaders.current.delete(step);
                    else stepHeaders.current.set(step, header);
                  }}
                  number={step}
                  title={title}
                  summary={
                    step === 1
                      ? mapStepSummary(map)
                      : step === 2 && settings.status === "loaded"
                        ? gridStepSummary({
                            width: map?.details.width_px ?? null,
                            height: map?.details.height_px ?? null,
                            columnsInput: workspace.columnsInput,
                            grid,
                            settings: settings.settings,
                          })
                        : step === 3 && settings.status === "loaded"
                          ? modelStepSummary(
                              settings.settings,
                              workspace.selectedModelId,
                            )
                          : step === 5 && map !== null
                            ? exportStepSummary(
                                exportState(trace),
                                workspace.downloaded,
                                workspace.download,
                              )
                            : undefined
                  }
                  state={state}
                  unavailableReason={
                    state === "unavailable" ? NO_MAP_REASON : undefined
                  }
                  open={step === workspace.openStep}
                  // One step is open at a time: opening one closes the others (FR-002).
                  onToggle={() => controller.openStep(step)}
                >
                  {step === 1 && settings.status === "loaded" ? (
                    <MapStep
                      settings={settings.settings}
                      map={map}
                      upload={workspace.upload}
                      onFile={loadMap}
                      lockedReason={lockedReason}
                    />
                  ) : step === 2 &&
                    settings.status === "loaded" &&
                    map !== null ? (
                    <GridStep
                      settings={settings.settings}
                      // Always the original's size: a grid is never calculated from a crop (FR-027).
                      width={map.details.width_px}
                      height={map.details.height_px}
                      proposal={workspace.proposal}
                      columnsInput={workspace.columnsInput}
                      cropConsent={workspace.cropConsent}
                      grid={grid}
                      confirmation={workspace.gridConfirmation}
                      onColumnsChange={controller.setColumns}
                      onCropConsentChange={controller.setCropConsent}
                      onConfirm={() => void controller.confirmGrid()}
                      onLoadMapAgain={loadMapAgain}
                      lockedReason={running ? gridLockedMessage() : undefined}
                    />
                  ) : step === 3 &&
                    settings.status === "loaded" &&
                    map !== null ? (
                    <ModelStep
                      settings={settings.settings}
                      selectedModelId={workspace.selectedModelId}
                      lastUsedModelId={workspace.lastUsedModelId}
                      showToolCalls={workspace.showToolCalls ?? true}
                      segmentMap={workspace.segmentMap}
                      running={running}
                      cancelling={isRunning(trace) && trace.cancelRequested}
                      start={startTraceAvailability(
                        workspace,
                        workspace.traceStart.status === "starting",
                      )}
                      startProblem={
                        workspace.traceStart.status === "refused"
                          ? workspace.traceStart.problem
                          : null
                      }
                      cancelProblem={
                        workspace.traceCancel.status === "refused"
                          ? workspace.traceCancel.problem
                          : null
                      }
                      onSelectModel={controller.selectModel}
                      onShowToolCallsChange={controller.setShowToolCalls}
                      onSegmentMapChange={controller.setSegmentMap}
                      onStart={() => void controller.startTrace()}
                      onCancel={() => void controller.cancelTrace()}
                      onLoadMapAgain={loadMapAgain}
                    />
                  ) : step === 5 &&
                    settings.status === "loaded" &&
                    map !== null ? (
                    <ExportStep
                      state={exportState(trace)}
                      // The same counts as the status area shows (SC-010).
                      counts={shownCounts(trace)}
                      cause={incompleteCause(trace)}
                      simulated={settings.settings.simulated}
                      download={workspace.download}
                      downloaded={workspace.downloaded}
                      onDownload={() => void controller.download()}
                      onTraceAgain={() => controller.openStep(3)}
                      onLoadMapAgain={loadMapAgain}
                    />
                  ) : null}
                </AccordionStep>
              </Fragment>
            );
          })}
        </aside>
      </div>

      <ConfirmDialog
        open={workspace.pendingConfirmation !== null}
        title={question.title}
        confirmLabel={question.confirmLabel}
        cancelLabel={question.cancelLabel}
        onConfirm={() => void controller.answerConfirmation(true)}
        onCancel={() => void controller.answerConfirmation(false)}
      >
        {question.text}
      </ConfirmDialog>
    </div>
  );
}
