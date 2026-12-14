import { useId } from "react";

import type { Problem, Settings } from "../../contract/generated/api";
import { Badge } from "../../design/components/Badge/Badge";
import { Button } from "../../design/components/Button/Button";
import { Checkbox } from "../../design/components/Checkbox/Checkbox";
import { Message } from "../../design/components/Message/Message";
import { RadioGroup, type RadioGroupProps } from "../../design/components/RadioGroup/RadioGroup";
import { Switch } from "../../design/components/Switch/Switch";
import {
  lastUsedLabel,
  loadMapAgainLabel,
  mapMustBeLoadedAgain,
  modelsLockedMessage,
  problemMessage,
  providerWithoutKeyReason,
  segmentMapHelp,
  segmentMapLabel,
  segmentMapLockedReason,
  showToolCallsLabel,
  startUnavailableMessage,
  traceNotCancelledTitle,
} from "../../workspace/messages";
import type { StartTraceAvailability } from "../../workspace/state";
import styles from "./ModelStep.module.css";

/*
 * The body of the Model step (FR-035 to FR-040): at its top the switch "Segment the map"
 * with its one line of help, when the backend offers segmentation (orchestrated trace,
 * FR-004, FR-005); the models as one single-choice list
 * grouped by provider, the tool-call checkbox, and Start trace, which is Cancel trace in
 * the same place while a trace runs, busy from the moment the cancel is sent until the
 * trace ends (FR-047, FR-065). After any ending it is Start trace again, which is the retry
 * (FR-050). A start or a cancel that failed is said beside the button (FR-066); when the
 * backend no longer has the map or the trace, with the map loaded again in one action.
 * It shows what it is given and holds no state.
 *
 * Every provider, model, name, description and their order come from the settings: the
 * step has no list of its own (FR-035, SC-015). Nothing of a trace's progress or outcome
 * is here: that is the status area's (FR-005).
 */

export type ModelStepProps = {
  settings: Settings;
  /** The selected model, or null while none is. */
  selectedModelId: string | null;
  /** The model of the most recent trace, marked "Last used" (FR-037); null when there is none. */
  lastUsedModelId: string | null;
  /** Whether tool calls are shown in the thinking feed. */
  showToolCalls: boolean;
  /** The switch "Segment the map"; shown only when the backend offers segmentation (FR-005). */
  segmentMap: boolean;
  /** A trace is running: the button cancels it and the list is locked (FR-040). */
  running: boolean;
  /** The cancel was sent and the trace has not ended yet: Cancel trace is busy. */
  cancelling: boolean;
  /** Whether Start trace is available, and otherwise why not (FR-039). */
  start: StartTraceAvailability;
  /** Why the last start was refused, or null. Shown beside the button until the next start. */
  startProblem: Problem | null;
  /** Why the last cancel failed, or null. Shown beside the button until it is asked for again. */
  cancelProblem: Problem | null;
  onSelectModel(modelId: string): void;
  onShowToolCallsChange(show: boolean): void;
  onSegmentMapChange(segment: boolean): void;
  onStart(): void;
  onCancel(): void;
  /** Sends the map the screen holds to the backend once more. */
  onLoadMapAgain(): void;
};

/** The one name the radios of the list share. */
const LIST_NAME = "model";

/** The one-line summary of the step's header: the selected model's name, as received. */
export function modelStepSummary(settings: Settings, selectedModelId: string | null): string | undefined {
  if (selectedModelId === null) return undefined;
  for (const provider of settings.providers) {
    const model = provider.models.find((candidate) => candidate.id === selectedModelId);
    if (model !== undefined) return model.name;
  }
  return undefined;
}

/** The providers and their models as the groups of the list, exactly as received. */
function groupsOf(settings: Settings, lastUsedModelId: string | null): RadioGroupProps["groups"] {
  return settings.providers.map((provider) => ({
    id: provider.id,
    legend: provider.name,
    // Listed all the same; none of it can be selected, and the legend says why (FR-036).
    disabledReason: provider.key_present ? undefined : providerWithoutKeyReason(),
    options: provider.models.map((model) => ({
      value: model.id,
      label: model.name,
      description: model.description,
      // Before the model's speed, in the row and in what is read (feature 004, FR-056).
      mark: model.id === lastUsedModelId ? <Badge tone="accent">{lastUsedLabel()}</Badge> : undefined,
    })),
  }));
}

export function ModelStep({
  settings,
  selectedModelId,
  lastUsedModelId,
  showToolCalls,
  segmentMap,
  running,
  cancelling,
  start,
  startProblem,
  cancelProblem,
  onSelectModel,
  onShowToolCallsChange,
  onSegmentMapChange,
  onStart,
  onCancel,
  onLoadMapAgain,
}: ModelStepProps) {
  const lockedReasonId = useId();
  const segmentHelpId = useId();
  const starting = !start.available && start.reason === "start_in_flight";
  // While the start is awaited the button is busy, which says so itself.
  const unavailableReason = start.available || starting ? undefined : startUnavailableMessage(start.reason);
  // One refusal at a time, the latest: a refused start comes after any cancel. A refused
  // start is not shown while a trace runs: that trace did start.
  const refusal =
    startProblem !== null && !running
      ? { title: "The trace was not started", problem: startProblem }
      : cancelProblem !== null
        ? { title: traceNotCancelledTitle(), problem: cancelProblem }
        : null;
  // The map cannot be loaded while a trace runs (FR-019), so it is not offered then.
  const loadAgain = refusal !== null && !running && mapMustBeLoadedAgain(refusal.problem);

  return (
    <>
      {settings.offers_segmentation === true ? (
        <div className={styles.segment}>
          <Switch
            checked={segmentMap}
            onChange={onSegmentMapChange}
            label={segmentMapLabel()}
            describedBy={segmentHelpId}
            // Also while the start is awaited: that trace is already being asked for.
            disabled={running || starting}
            disabledReason={segmentMapLockedReason()}
          />
          <p id={segmentHelpId} className={styles.help}>
            {segmentMapHelp()}
          </p>
        </div>
      ) : null}
      <RadioGroup
        name={LIST_NAME}
        label="Model"
        groups={groupsOf(settings, lastUsedModelId)}
        value={selectedModelId}
        onChange={onSelectModel}
        locked={running}
        // Stated beneath the button, where the reasons of this step are: a line added to
        // the list would push the button down as the trace starts (FR-040).
        lockedReasonId={lockedReasonId}
      />

      <Checkbox checked={showToolCalls} onChange={onShowToolCallsChange} label={showToolCallsLabel()} />

      <div className={styles.action}>
        {/* One button in one place: what it says and does changes, and focus stays on it. */}
        {running ? (
          <Button key="trace" variant="outline" className={styles.button} busy={cancelling} onClick={onCancel}>
            Cancel trace
          </Button>
        ) : (
          <Button
            key="trace"
            variant="primary"
            className={styles.button}
            busy={starting}
            disabledReason={unavailableReason}
            onClick={onStart}
          >
            Start trace
          </Button>
        )}
        {running ? (
          <p id={lockedReasonId} className="unavailable-reason">
            {modelsLockedMessage()}
          </p>
        ) : null}
        {refusal === null ? null : (
          <Message
            tone="error"
            title={refusal.title}
            announce="assertive"
            action={loadAgain ? <Button onClick={onLoadMapAgain}>{loadMapAgainLabel()}</Button> : undefined}
          >
            {problemMessage(refusal.problem)}
          </Message>
        )}
      </div>
    </>
  );
}
