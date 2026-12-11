import { useId, useLayoutEffect, useMemo, useRef } from "react";

import { FeedLine } from "../design/components/FeedLine/FeedLine";
import type { FeedEntry } from "../trace/machine";
import { feedLabel, itemIgnoredMessage, toolCallFailedWord, toolCallMessage } from "../workspace/messages";
import styles from "./Feed.module.css";

export type FeedProps = {
  /** Every entry the trace holds, in the order received; tool calls are always among them. */
  entries: readonly FeedEntry[];
  /** The tool-call checkbox of the Model step: applies to the whole feed (FR-038). */
  showToolCalls: boolean;
};

/** How near the end, in the box's own units, still counts as "at the end". */
const END_TOLERANCE = 2;

/** One entry as a line. Memoised by the line itself, which is given only strings. */
function line(entry: FeedEntry) {
  const label = feedLabel(entry.kind);
  switch (entry.kind) {
    case "reasoning":
      return (
        <FeedLine key={entry.seq} kind="reasoning" label={label}>
          {entry.text}
        </FeedLine>
      );
    case "tool_call":
      return entry.outcome === "failed" ? (
        <FeedLine key={entry.seq} kind="tool_call_failed" label={label} failedText={toolCallFailedWord()}>
          {toolCallMessage(entry)}
        </FeedLine>
      ) : (
        <FeedLine key={entry.seq} kind="tool_call_succeeded" label={label}>
          {toolCallMessage(entry)}
        </FeedLine>
      );
    case "item_ignored":
      return (
        <FeedLine key={entry.seq} kind="item_ignored" label={label}>
          {itemIgnoredMessage(entry.cause)}
        </FeedLine>
      );
  }
}

/**
 * The thinking feed (FR-043, FR-044): the model's reasoning and, when asked for, its tool
 * calls, in the order received, in a box that scrolls. Every line stays in the document
 * however long the feed grows; lines off screen are skipped by the browser (research R11).
 *
 * It follows new lines only while the user is at the end: someone reading further up is
 * left where they are. It announces nothing (FR-069): the status area above it does.
 */
export function Feed({ entries, showToolCalls }: FeedProps) {
  const headingId = useId();
  const box = useRef<HTMLElement>(null);
  /** Whether the user is at the end of the feed. True until they scroll away from it. */
  const atEnd = useRef(true);

  // The stored list itself with tool calls; without, a copy kept until either changes.
  const shown = useMemo(
    () => (showToolCalls ? entries : entries.filter((entry) => entry.kind !== "tool_call")),
    [entries, showToolCalls],
  );

  // Before the browser paints, so the new line is never seen below the edge and then jumped to.
  useLayoutEffect(() => {
    const element = box.current;
    if (element === null) return;
    // An emptied feed is a new trace: it is followed from its first line.
    if (shown.length === 0) atEnd.current = true;
    if (atEnd.current) element.scrollTop = element.scrollHeight;
  }, [shown]);

  const onScroll = () => {
    const element = box.current;
    if (element === null) return;
    atEnd.current = element.scrollHeight - element.scrollTop - element.clientHeight <= END_TOLERANCE;
  };

  return (
    <div className={styles.feed}>
      <h3 id={headingId} className={styles.heading}>
        Model thinking
      </h3>
      {/* A region of its own, named by the heading. It scrolls, so it must be a stop for the
          keyboard, or the lines above the fold could not be reached without a pointer (FR-067);
          that is the one case the lint rule against a stop on something that is not a control
          does not know. */}
      {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
      <section ref={box} className={styles.box} aria-labelledby={headingId} tabIndex={0} onScroll={onScroll}>
        <ul className={styles.lines}>{shown.map(line)}</ul>
      </section>
    </div>
  );
}
