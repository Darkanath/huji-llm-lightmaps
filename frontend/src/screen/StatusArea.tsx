import { Badge, type BadgeProps } from "../design/components/Badge/Badge";
import { Progress } from "../design/components/Progress/Progress";
import { isEnded, isRunning, type EndedStatus, type EndedTrace, type RunningTrace, type TraceState } from "../trace/machine";
import { formatDuration, formatMoney, formatNumber } from "../workspace/format";
import {
  itemCountLabel,
  phasePositionMessage,
  statusListBreak,
  statusPhraseBreak,
  traceCancellingMessage,
  traceIdleMessage,
  traceOutcomeLabel,
  traceReasonMessage,
  traceStartingMessage,
} from "../workspace/messages";
import { Feed } from "./Feed";
import styles from "./StatusArea.module.css";

export type StatusAreaProps = {
  /** The trace: everything shown here comes from it (FR-005). */
  trace: TraceState;
  /** The tool-call checkbox of the Model step, for the feed (FR-038). */
  showToolCalls: boolean;
};

/** The tone of each outcome's badge. The badge says the outcome in words as well. */
const OUTCOME_TONE: Record<EndedStatus, BadgeProps["tone"]> = {
  completed: "success",
  cancelled: "neutral",
  failed: "error",
  capped: "warning",
};

/**
 * How far a running trace has come, from 0 to 1, by the backend's own numbers (FR-042): the
 * middle of the current phase. So the first phase already shows some of the bar, and the
 * last never shows it full: the trace is over only when the backend says so.
 */
function progressOf(trace: RunningTrace): number | undefined {
  const { phase } = trace;
  if (phase === null || phase.total <= 0) return undefined;
  return (phase.position - 1 / 2) / phase.total;
}

/**
 * The break between two parts, in the text and not on the screen: the layout separates the
 * parts for the eye, and this separates them for whoever has the region read out.
 */
function Break({ list = false }: { list?: boolean }) {
  return <span className="visually-hidden">{list ? statusListBreak() : statusPhraseBreak()}</span>;
}

/**
 * The phase by name, its position among the phases, and the model in use (FR-041). Once a
 * cancel was asked for, that the trace is being cancelled stands where the phase's name
 * was, until the ending event arrives (FR-047, FR-065).
 */
function Running({ trace }: { trace: RunningTrace }) {
  const { phase } = trace;
  const doing = trace.cancelRequested
    ? traceCancellingMessage()
    : phase === null
      ? traceStartingMessage()
      : phase.name;
  return (
    <span className={styles.phase}>
      <strong className={styles.phaseName}>{doing}</strong>
      <Break />
      <span className={styles.detail}>
        {[phase === null ? null : phasePositionMessage(phase), trace.model.name]
          .filter((part) => part !== null)
          .join(" · ")}
      </span>
    </span>
  );
}

/** The outcome, the counts, then the model, the time and the cost where they are reported. */
function Ended({ trace }: { trace: EndedTrace }) {
  const { counts } = trace;
  const facts = [
    trace.model.name,
    trace.elapsedSeconds === null ? null : formatDuration(trace.elapsedSeconds),
    trace.cost === null ? null : formatMoney(trace.cost),
  ].filter((fact) => fact !== null);
  return (
    <>
      <span className={styles.summary}>
        <Badge tone={OUTCOME_TONE[trace.status]} icon>
          {traceOutcomeLabel(trace.status)}
        </Badge>
        <Break />
        <span className={styles.counts}>
          {(["walls", "portals", "lights"] as const).map((kind, index) => (
            <span key={kind} className={styles.count}>
              {index === 0 ? null : <Break list />}
              <span className={styles.number}>{formatNumber(counts[kind])}</span> {itemCountLabel(kind, counts[kind])}
            </span>
          ))}
        </span>
        <Break />
        <span className={styles.facts}>{facts.join(" · ")}</span>
      </span>
      {trace.reason === null ? null : (
        <>
          <Break />
          <span className={styles.reason}>{traceReasonMessage(trace.reason)}</span>
        </>
      )}
    </>
  );
}

/**
 * The status area (FR-005, FR-041 to FR-049): which phase a running trace is in and how far
 * it has come; how an ended one ended (complete, cancelled, failed or stopped at the budget
 * cap), why when the backend says why, what it placed, and how long it took and what it
 * cost where those are reported; and beneath, the thinking feed. It renders from the trace state and holds nothing itself.
 *
 * The phase, the outcome and the reason are one live region, there from the start, so each
 * change of them is announced (FR-069). The bar and the feed are outside it: a feed line is
 * not read out as it arrives.
 */
export function StatusArea({ trace, showToolCalls }: StatusAreaProps) {
  return (
    <div className={styles.area}>
      {/* An <output> is a live region of itself (role status). It holds phrasing only. */}
      <output className={styles.status}>
        {isRunning(trace) ? (
          <Running trace={trace} />
        ) : isEnded(trace) ? (
          <Ended trace={trace} />
        ) : (
          <span className={styles.idle}>{traceIdleMessage()}</span>
        )}
      </output>
      {isRunning(trace) ? <Progress label="Trace progress" labelHidden value={progressOf(trace)} active /> : null}
      {trace.status === "idle" ? null : <Feed entries={trace.feed} showToolCalls={showToolCalls} />}
    </div>
  );
}
