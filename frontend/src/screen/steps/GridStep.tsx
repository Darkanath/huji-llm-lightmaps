import { useId, useRef } from "react";

import type { ConfirmedGrid, Problem, Settings } from "../../contract/generated/api";
import { Badge } from "../../design/components/Badge/Badge";
import { Button } from "../../design/components/Button/Button";
import { Checkbox } from "../../design/components/Checkbox/Checkbox";
import { Message } from "../../design/components/Message/Message";
import { NumberField } from "../../design/components/NumberField/NumberField";
import { Progress } from "../../design/components/Progress/Progress";
import { calculateGrid, exactFitSuggestions, parseColumns } from "../../grid/grid";
import type { GridResult } from "../../grid/grid";
import { formatNumber, formatPixels } from "../../workspace/format";
import {
  confirmUnavailableMessage,
  cropConsentLabel,
  cropOfferMessage,
  exactFitLabel,
  exactFitsHeading,
  gridChangeNote,
  gridConfirmedMessage,
  gridFillsImageMessage,
  gridRefusalMessage,
  gridSummaryMessage,
  loadMapAgainLabel,
  mapGoneMessage,
  mapMustBeLoadedAgain,
  noProposalMessage,
  problemMessage,
  proposalFailedMessage,
  proposalSourceExplanation,
  proposalWaitingMessage,
  columnsSuggestionLabel,
} from "../../workspace/messages";
import type { ProposalState } from "../../workspace/state";
import styles from "./GridStep.module.css";

/*
 * The body of the Grid step (FR-020 to FR-034). On every render it applies the grid rule
 * to the text of the columns field and the ORIGINAL size of the image (FR-027), and shows
 * what follows: rows and cell size, the exact fits, and one of "fills the image", the crop
 * offer with its consent, or the refusal with the nearest usable value.
 *
 * It shows what it is given and holds no state: the text of the field, the consent and the
 * confirmed grid are the caller's, and every change goes out through a callback. Every
 * limit and count comes from the settings (SC-004, SC-015), every sentence from
 * workspace/messages.ts.
 */

/** The proposal as the step shows it: the state's, or that asking for it failed. */
export type GridStepProposal = ProposalState;

/** Where the confirmation stands: not asked, awaited (FR-065), or refused by the backend. */
export type GridStepConfirmation =
  | { readonly status: "idle" }
  | { readonly status: "confirming" }
  | { readonly status: "refused"; readonly problem: Problem };

export type GridStepProps = {
  settings: Settings;
  /** The width of the original image, in its pixels. */
  width: number;
  /** The height of the original image, in its pixels. */
  height: number;
  proposal: GridStepProposal;
  /** The text of the columns field, exactly as it is to be shown. */
  columnsInput: string;
  cropConsent: boolean;
  /** The grid the backend confirmed, or null while none is confirmed. */
  grid: ConfirmedGrid | null;
  confirmation: GridStepConfirmation;
  /** The whole text of the field after a change, or the columns of a chosen suggestion. */
  onColumnsChange(text: string): void;
  onCropConsentChange(checked: boolean): void;
  onConfirm(): void;
  /** Sends the map the screen holds to the backend once more. */
  onLoadMapAgain(): void;
  /** Why the grid cannot be changed now (a trace is running, FR-034). */
  lockedReason?: string | undefined;
};

/** What the text of the field gives on this image: nothing, a grid, or a refusal. */
function gridOf(width: number, height: number, text: string, maxColumns: number): GridResult | null {
  const parsed = parseColumns(text, maxColumns);
  if (parsed.kind === "none") return null;
  if (parsed.kind === "columns_out_of_range") return { usable: false, kind: parsed.kind };
  return calculateGrid(width, height, parsed.columns, maxColumns);
}

/**
 * The one-line summary of the step's header (FR-003): the grid and whether it is confirmed.
 * A confirmed grid is the backend's; otherwise the grid the field gives, when it gives one.
 * Undefined with no map.
 */
export function gridStepSummary(input: {
  /** The size of the original image; null with no map. */
  readonly width: number | null;
  readonly height: number | null;
  readonly columnsInput: string;
  readonly grid: ConfirmedGrid | null;
  readonly settings: Pick<Settings, "max_columns">;
}): string | undefined {
  const { width, height, columnsInput, grid, settings } = input;
  if (grid !== null) return gridSummaryMessage(grid, true);
  if (width === null || height === null) return undefined;
  const current = gridOf(width, height, columnsInput, settings.max_columns);
  return gridSummaryMessage(current !== null && current.usable ? current : null, false);
}

export function GridStep({
  settings,
  width,
  height,
  proposal,
  columnsInput,
  cropConsent,
  grid,
  confirmation,
  onColumnsChange,
  onCropConsentChange,
  onConfirm,
  onLoadMapAgain,
  lockedReason,
}: GridStepProps) {
  const field = useRef<HTMLInputElement>(null);
  const fitsReasonId = useId();

  const locked = lockedReason !== undefined && lockedReason !== "";
  const maxColumns = settings.max_columns;
  const current = gridOf(width, height, columnsInput, maxColumns);
  const usable = current !== null && current.usable ? current : null;
  const refusal = current !== null && !current.usable ? current : null;
  /** The nearest usable value, when the refusal is about the crop and there is one (FR-024). */
  const nearest = refusal?.kind === "crop_too_large" ? refusal.nearest_columns : null;
  // After confirmation the backend's answer is the one shown.
  const shown = grid ?? usable;

  // The fits nearest the number in the field, whatever its size; with no number there, in
  // rising order. The number in the field is never among them.
  const typed = parseColumns(columnsInput, Number.MAX_SAFE_INTEGER);
  const fits = exactFitSuggestions(
    width,
    height,
    typed.kind === "columns" ? typed.columns : 0,
    maxColumns,
    settings.suggestion_count,
  );

  /** A one-click value: it sets the field, and the field takes the focus the pill loses. */
  const choose = (columns: number) => {
    if (locked) return;
    onColumnsChange(String(columns));
    field.current?.focus();
  };

  const backendRefusal = confirmation.status === "refused" ? confirmation.problem : null;
  const backendNearest = backendRefusal?.nearest_columns;
  // The same recovery from two places; its button is shown once.
  const proposalMapGone = proposal.status === "failed" && proposal.loadMapAgain === true;
  const confirmationMapGone = backendRefusal !== null && mapMustBeLoadedAgain(backendRefusal);

  const cannotConfirm = locked
    ? lockedReason
    : current === null
      ? confirmUnavailableMessage("no_columns")
      : !current.usable
        ? confirmUnavailableMessage("refused")
        : !current.exact && !cropConsent
          ? confirmUnavailableMessage("consent_needed")
          : undefined;

  return (
    <>
      {proposal.status === "waiting" ? <Progress label={proposalWaitingMessage()} /> : null}
      {proposal.status === "available" ? (
        <p className={styles.proposal}>
          <Badge tone={proposal.source === "detected" ? "info" : "warning"}>
            {proposal.source === "detected" ? "Detected" : "Estimated"}
          </Badge>
          <span className={styles.text}>{proposalSourceExplanation(proposal.source)}</span>
        </p>
      ) : null}
      {proposal.status === "not_available" ? (
        <div className={styles.lines}>
          <p className={styles.text}>{noProposalMessage()}</p>
          {proposal.reason === "" ? null : <p className={styles.note}>{proposal.reason}</p>}
        </div>
      ) : null}
      {proposal.status === "failed" && !proposalMapGone ? (
        <p className={styles.text}>{proposalFailedMessage()}</p>
      ) : null}
      {/* The backend no longer has the map: typing the columns would not help; the map would. */}
      {proposalMapGone ? (
        <>
          <p className={styles.text}>{mapGoneMessage()}</p>
          {confirmationMapGone ? null : (
            <div className={styles.own}>
              <Button disabledReason={lockedReason} onClick={onLoadMapAgain}>
                {loadMapAgainLabel()}
              </Button>
            </div>
          )}
        </>
      ) : null}

      <div className={styles.lines}>
        <NumberField
          ref={field}
          label="Columns"
          value={columnsInput}
          onChange={onColumnsChange}
          error={backendRefusal === null ? undefined : problemMessage(backendRefusal)}
          disabled={locked}
          disabledReason={lockedReason}
        />
        {/* The backend no longer has the map: the recovery, in one click (plan.md, "Failures"). */}
        {confirmationMapGone ? (
          <div className={styles.own}>
            <Button disabledReason={lockedReason} onClick={onLoadMapAgain}>
              {loadMapAgainLabel()}
            </Button>
          </div>
        ) : null}
        {typeof backendNearest === "number" ? (
          <div className={styles.own}>
            <Button disabledReason={lockedReason} onClick={() => choose(backendNearest)}>
              {columnsSuggestionLabel(backendNearest)}
            </Button>
          </div>
        ) : null}
      </div>

      {shown === null ? null : (
        <dl className={styles.values}>
          <div className={styles.value}>
            <dt>Rows</dt>
            <dd>{formatNumber(shown.rows)}</dd>
          </div>
          <div className={styles.value}>
            <dt>Cell size</dt>
            <dd>{formatPixels(shown.cell_size_px)}</dd>
          </div>
        </dl>
      )}

      {fits.length === 0 ? null : (
        <fieldset className={styles.group}>
          <legend className={styles.heading}>{exactFitsHeading()}</legend>
          <div className={styles.fits}>
            {fits.map((fit) => (
              <Button
                key={fit.columns}
                variant="pill"
                className={locked ? styles.lockedFit : undefined}
                aria-disabled={locked ? "true" : undefined}
                aria-describedby={locked ? fitsReasonId : undefined}
                onClick={() => choose(fit.columns)}
              >
                {exactFitLabel(fit.columns, fit.rows)}
              </Button>
            ))}
          </div>
          {/* Said once for the row, and tied to every pill of it. */}
          {locked ? (
            <p id={fitsReasonId} className="unavailable-reason">
              {lockedReason}
            </p>
          ) : null}
        </fieldset>
      )}

      {grid !== null ? (
        <div className={styles.lines} data-testid="grid-confirmed">
          <p className={styles.proposal}>
            <Badge tone="success" icon>
              Confirmed
            </Badge>
          </p>
          <p className={styles.text}>{gridConfirmedMessage(grid)}</p>
        </div>
      ) : (
        <>
          {usable?.exact === true ? <p className={styles.text}>{gridFillsImageMessage()}</p> : null}
          {usable?.exact === false ? (
            <div className={styles.lines}>
              <p className={styles.text}>{cropOfferMessage(usable)}</p>
              <Checkbox
                checked={cropConsent}
                onChange={onCropConsentChange}
                label={cropConsentLabel()}
                disabled={locked}
                disabledReason={lockedReason}
              />
            </div>
          ) : null}
          {refusal === null ? null : (
            <Message
              tone="error"
              title="This number of columns cannot be used"
              announce="polite"
              action={
                nearest === null ? undefined : (
                  <Button disabledReason={lockedReason} onClick={() => choose(nearest)}>
                    {columnsSuggestionLabel(nearest)}
                  </Button>
                )
              }
            >
              {gridRefusalMessage(refusal, maxColumns)}
            </Message>
          )}

          <div className={styles.own}>
            <Button
              variant="primary"
              busy={confirmation.status === "confirming"}
              disabledReason={cannotConfirm}
              onClick={onConfirm}
            >
              Confirm grid
            </Button>
          </div>
        </>
      )}

      <p className={styles.note}>{gridChangeNote()}</p>
    </>
  );
}
