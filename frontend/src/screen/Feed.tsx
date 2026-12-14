import { useEffect, useId, useLayoutEffect, useMemo, useRef } from "react";

import { FeedLine } from "../design/components/FeedLine/FeedLine";
import type { FeedEntry } from "../trace/machine";
import {
  changeMessage,
  feedLabel,
  itemIgnoredMessage,
  toolCallFailedWord,
  toolCallMessage,
} from "../workspace/messages";
import styles from "./Feed.module.css";

export type FeedProps = {
  /** Every entry the trace holds, in the order received; tool calls are always among them. */
  entries: readonly FeedEntry[];
  /** The tool-call checkbox of the Model step: applies to the whole feed (FR-038). */
  showToolCalls: boolean;
};

/** How near the end, in the box's own units, still counts as "at the end". */
const END_TOLERANCE = 2;

/**
 * A key for the entry: its event's position in the stream. One event can give more than one
 * line (an opened wall and a piece of it that was not drawn), and those lines follow each
 * other; a line after the first of its event is given its place among them as well.
 */
function keyOf(entry: FeedEntry, index: number, entries: readonly FeedEntry[]): string | number {
  let earlier = 0;
  while (entries[index - earlier - 1]?.seq === entry.seq) earlier += 1;
  return earlier === 0 ? entry.seq : `${entry.seq}#${earlier}`;
}

/** One entry as a line. Memoised by the line itself, which is given only strings. */
function line(entry: FeedEntry, index: number, entries: readonly FeedEntry[]) {
  const label = feedLabel(entry.kind);
  const key = keyOf(entry, index, entries);
  switch (entry.kind) {
    case "reasoning":
      return (
        <FeedLine key={key} kind="reasoning" label={label}>
          {entry.text}
        </FeedLine>
      );
    case "tool_call":
      return entry.outcome === "failed" ? (
        <FeedLine key={key} kind="tool_call_failed" label={label} failedText={toolCallFailedWord()}>
          {toolCallMessage(entry)}
        </FeedLine>
      ) : (
        <FeedLine key={key} kind="tool_call_succeeded" label={label}>
          {toolCallMessage(entry)}
        </FeedLine>
      );
    case "item_ignored":
      return (
        <FeedLine key={key} kind="item_ignored" label={label}>
          {itemIgnoredMessage(entry.cause)}
        </FeedLine>
      );
    // Always shown: the tool-call checkbox hides tool calls and nothing else.
    case "change":
      return (
        <FeedLine key={key} kind="change" label={label}>
          {changeMessage(entry)}
        </FeedLine>
      );
  }
}

/**
 * The thinking feed (FR-043, FR-044): the model's reasoning, every change to items already
 * on the map and, when asked for, the tool calls, in the order received, in a box that scrolls. Every line stays in the document
 * however long the feed grows; lines off screen are skipped by the browser (research R11).
 *
 * It follows new lines only while the user is at the end: someone reading further up is
 * left where they are. It announces nothing (FR-069): the status area above it does.
 */
/** Scrolls to the end and notes where that was: the browser stops at the last place it can. */
function goToEnd(element: HTMLElement, pinnedTop: { current: number | null }): void {
  element.scrollTop = element.scrollHeight;
  pinnedTop.current = element.scrollTop;
}

export function Feed({ entries, showToolCalls }: FeedProps) {
  const headingId = useId();
  const box = useRef<HTMLElement>(null);
  const list = useRef<HTMLUListElement>(null);
  /** Whether the user is at the end of the feed. True until they scroll away from it. */
  const atEnd = useRef(true);
  // Where the feed last put itself, until the user scrolls elsewhere.
  const pinnedTop = useRef<number | null>(null);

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
    if (atEnd.current) goToEnd(element, pinnedTop);
  }, [shown]);

  // A line out of view is sized by an estimate and takes its real height once the feed has
  // scrolled to it (FeedLine: content-visibility). A feed at its end then follows the growth.
  useEffect(() => {
    const lines = list.current;
    if (lines === null || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      const element = box.current;
      if (element !== null && atEnd.current) goToEnd(element, pinnedTop);
    });
    observer.observe(lines);
    return () => observer.disconnect();
  }, []);

  const onScroll = () => {
    const element = box.current;
    if (element === null) return;
    if (element.scrollHeight - element.scrollTop - element.clientHeight <= END_TOLERANCE) {
      atEnd.current = true;
      return;
    }
    // Not at the end, but where the feed put itself: its own scroll, reported after the
    // lines it reached grew. The user has not moved, so it goes on to the end.
    if (atEnd.current && element.scrollTop === pinnedTop.current) {
      goToEnd(element, pinnedTop);
      return;
    }
    atEnd.current = false;
    pinnedTop.current = null;
  };

  return (
    <div className={styles.feed}>
      <h3 id={headingId} className={styles.heading}>
        Model thinking
      </h3>
      {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a named region that scrolls must be a keyboard stop, or its lines cannot be reached without a pointer (FR-067) */}
      <section ref={box} className={styles.box} aria-labelledby={headingId} tabIndex={0} onScroll={onScroll}>
        <ul ref={list} className={styles.lines}>
          {shown.map(line)}
        </ul>
      </section>
    </div>
  );
}
