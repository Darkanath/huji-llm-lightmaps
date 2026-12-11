import { useId } from "react";

import type { Problem, Settings } from "../../contract/generated/api";
import { Button } from "../../design/components/Button/Button";
import { Checkbox } from "../../design/components/Checkbox/Checkbox";
import { Message } from "../../design/components/Message/Message";
import { RadioGroup, type RadioGroupProps } from "../../design/components/RadioGroup/RadioGroup";
import {
  modelsLockedMessage,
  problemMessage,
  providerWithoutKeyReason,
  showToolCallsLabel,
  startUnavailableMessage,
} from "../../workspace/messages";
import type { StartTraceAvailability } from "../../workspace/state";
import styles from "./ModelStep.module.css";

/*
 * The body of the Model step (FR-035 to FR-040): the models as one single-choice list
 * grouped by provider, the tool-call checkbox, and Start trace, which is Cancel trace in
 * the same place while a trace runs, busy from the moment the cancel is sent until the
 * trace ends (FR-047, FR-065). After any ending it is Start trace again, which is the retry
 * (FR-050). It shows what it is given and holds no state.
 *
 * Every provider, model, name, description and their order come from the settings: the
 * step has no list of its own (FR-035, SC-015). Nothing of a trace's progress or outcome
 * is here: that is the status area's (FR-005).
 */

export type ModelStepProps = {
  settings: Settings;
  /** The selected model, or null while none is. */
  selectedModelId: string | null;
  /** Whether tool calls are shown in the thinking feed. */
  showToolCalls: boolean;
  /** A trace is running: the button cancels it and the list is locked (FR-040). */
  running: boolean;
  /** The cancel was sent and the trace has not ended yet: Cancel trace is busy. */
  cancelling: boolean;
  /** Whether Start trace is available, and otherwise why not (FR-039). */
  start: StartTraceAvailability;
  /** Why the last start was refused, or null. Shown beside the button until the next start. */
  startProblem: Problem | null;
  onSelectModel(modelId: string): void;
  onShowToolCallsChange(show: boolean): void;
  onStart(): void;
  onCancel(): void;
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
function groupsOf(settings: Settings): RadioGroupProps["groups"] {
  return settings.providers.map((provider) => ({
    id: provider.id,
    legend: provider.name,
    // Listed all the same; none of it can be selected, and the legend says why (FR-036).
    disabledReason: provider.key_present ? undefined : providerWithoutKeyReason(),
    options: provider.models.map((model) => ({
      value: model.id,
      label: model.name,
      description: model.description,
    })),
  }));
}

export function ModelStep({
  settings,
  selectedModelId,
  showToolCalls,
  running,
  cancelling,
  start,
  startProblem,
  onSelectModel,
  onShowToolCallsChange,
  onStart,
  onCancel,
}: ModelStepProps) {
  const lockedReasonId = useId();
  const starting = !start.available && start.reason === "start_in_flight";
  // While the start is awaited the button is busy, which says so itself.
  const unavailableReason = start.available || starting ? undefined : startUnavailableMessage(start.reason);

  return (
    <>
      <RadioGroup
        name={LIST_NAME}
        label="Model"
        groups={groupsOf(settings)}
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
        {startProblem === null || running ? null : (
          <Message tone="error" title="The trace was not started" announce="assertive">
            {problemMessage(startProblem)}
          </Message>
        )}
      </div>
    </>
  );
}
