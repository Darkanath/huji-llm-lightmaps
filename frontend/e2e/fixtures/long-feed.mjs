// The test-only scenario of the performance test (e2e/stories/performance.spec.ts; T116 of
// feature 002, raised by T017 of feature 004): a trace that leaves 2,000 items on the map
// and sends 2,000 feed lines, the numbers of spec SC-019 of feature 004, and then
// completes. Among the lines are changes and removals of items already placed, and every
// item is placed as provisional and accepted later, as a team's trace does. It is made
// here, written into config/.e2e/ (which git ignores) and mounted into the stand-in's
// scenario folder by compose.e2e.yaml for that one test. It is never placed in
// standin/scenarios/: the image holds only the named scenarios.
//
//   node e2e/fixtures/long-feed.mjs      writes the file and prints where
//
// Everything in it is made by counting, so it is the same file every time. The words are
// sample content, as the scenario files' are.
import { mkdirSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";

/** The scenario's name: its file's name without the ending, and the tests' tag. */
export const LONG_FEED = "long-feed";
/** SC-019: how many items are on the map when the trace has ended. */
export const PLACED_ITEMS = 2000;
/** SC-019: how many lines the feed receives, tool calls and changes among them. */
export const FEED_LINES = 2000;

const CONFIG_COPIES = resolve(import.meta.dirname, "../../../config/.e2e");

// One round is two items and two feed lines: a thousand rounds are the two numbers above.
const ITEMS_PER_ROUND = 2;
const ROUNDS = PLACED_ITEMS / ITEMS_PER_ROUND;
// The second line of every twentieth round reports a change to that round's items: a move
// and a removal by turns. An item removed is placed again under a new identifier, so the
// map still ends with the number above. After it, the twenty rounds' items are accepted.
const ROUNDS_PER_CHANGE = 20;
/** How many of the feed's lines report a change or a removal; they are shown whatever the tool-call setting. */
export const CHANGE_LINES = ROUNDS / ROUNDS_PER_CHANGE;

/** The phases, each with the round it starts at and what its rounds place. */
const PHASES = [
  { name: "Reading the map", from: 0, places: "wall_placed" },
  { name: "Tracing walls", from: 100, places: "wall_placed" },
  { name: "Placing portals", from: 700, places: "portal_placed" },
  { name: "Placing light sources", from: 900, places: "light_placed" },
];

const TOOLS = ["crop_region", "detect_segments", "snap_points", "join_endpoints"];

/** Parts of sentences; a line is one to six of them, so some fit a line and some wrap. */
const PARTS = [
  "The north wall runs straight along the grid line.",
  "A doorway opens between the two rooms here, a little narrower than one cell.",
  "This dark stroke is the edge of a table, not a wall, and is left out.",
  "The corridor turns east after three cells and ends at a closed door.",
  "Two candidates overlap; the longer one follows the wall and the other is dropped.",
  "A brazier stands in the corner, so a light source goes at the middle of its cell.",
];

/** A position of the map by its fractions, on a grid line or a quarter of a cell. */
const point = (u, v) => ({ u, v, snap: 4 });
/** A fraction that moves through the whole range as the number counts up. */
const spread = (number, modulus) => (number % modulus) / modulus;

/** The text of feed line `line`: its number first, so that no two lines are the same. */
function reasoning(line) {
  const count = 1 + (line % PARTS.length);
  const parts = Array.from({ length: count }, (_, index) => PARTS[(line + index) % PARTS.length]);
  return `Step ${line + 1}. ${parts.join(" ")}`;
}

function feedLine(line) {
  // Every fifth line is a tool call, and every tenth of those failed.
  if (line % 5 !== 4) return { type: "reasoning", text: reasoning(line) };
  const call = (line - 4) / 5;
  const failed = call % 10 === 9;
  return {
    type: "tool_call",
    tool: TOOLS[call % TOOLS.length],
    request_summary: `region ${call + 1}`,
    outcome: failed ? "failed" : "succeeded",
    outcome_summary: failed ? "one point is outside the map" : `${1 + (call % 7)} candidates`,
  };
}

const PREFIX = { wall_placed: "w", portal_placed: "p", light_placed: "l" };
const WHY_MOVED = "The line follows the wall a little further along than first drawn.";
const WHY_REMOVED = "A shadow on the floor, not part of the map's geometry.";

/** Where item `number` stands: a light's position, or the two ends of a short segment. */
function place(type, number) {
  const u = spread(number * 37, 97) * 0.95;
  const v = spread(number * 53, 89) * 0.95;
  if (type === "light_placed") return { position: point(u, v) };
  // A short segment, along the grid one way or the other.
  const along = number % 2 === 0;
  return { a: point(u, v), b: along ? point(u + 0.05, v) : point(u, v + 0.05) };
}

/** Item `number`, placed as one that can still change. */
function item(type, number) {
  return { type, id: `${PREFIX[type]}${number + 1}`, ...place(type, number), state: "provisional" };
}

/** The scenario, as the object its file holds. */
export function longFeedScenario() {
  const scripted = [];
  let line = 0;
  let placed = 0;
  let changes = 0;
  /** The items placed since the last acceptance and still on the map. */
  let waiting = [];
  for (let round = 0; round < ROUNDS; round += 1) {
    const starting = PHASES.findIndex((phase) => phase.from === round);
    if (starting !== -1) {
      scripted.push({
        type: "phase_started",
        name: PHASES[starting].name,
        position: starting + 1,
        total: PHASES.length,
      });
    }
    const phase = PHASES.findLast((candidate) => candidate.from <= round);
    const ofRound = [];
    for (let index = 0; index < ITEMS_PER_ROUND; index += 1) ofRound.push(item(phase.places, placed++));
    scripted.push(...ofRound);
    waiting.push(...ofRound.map((one) => one.id));

    scripted.push(feedLine(line++));
    if (round % ROUNDS_PER_CHANGE !== ROUNDS_PER_CHANGE - 1) {
      scripted.push(feedLine(line++));
      continue;
    }
    // The round's second line is a change. The extra item takes a number past every round's.
    line += 1;
    changes += 1;
    if (changes % 2 === 1) {
      const moved = ofRound[0];
      scripted.push({
        type: "items_changed",
        items: [{ id: moved.id, ...place(phase.places, PLACED_ITEMS + changes) }],
        by: "Reviewer",
        reason: WHY_MOVED,
      });
    } else {
      const removed = ofRound[1];
      scripted.push({ type: "items_removed", ids: [removed.id], by: "Reviewer", reason: WHY_REMOVED });
      const again = item(phase.places, PLACED_ITEMS + changes);
      scripted.push(again);
      waiting = [...waiting.filter((id) => id !== removed.id), again.id];
    }
    scripted.push({ type: "items_accepted", ids: waiting });
    waiting = [];
  }
  scripted.push({ type: "completed" });
  if (line !== FEED_LINES || changes !== CHANGE_LINES) {
    throw new Error(`The long feed has ${line} lines and ${changes} changes, not ${FEED_LINES} and ${CHANGE_LINES}.`);
  }

  const last = scripted.length - 1;
  return {
    description:
      "Test only, for the end-to-end performance test: 2,000 items left on the map and 2,000 feed lines, changes and removals among them, then completed. Made by frontend/e2e/fixtures/long-feed.mjs; never shipped in the image.",
    providers_without_key: [],
    upload: { reject: null },
    proposal: { available: true, source: "detected", cell_px: 70 },
    trace: {
      events: scripted.map((event, index) => ({ at: index / last, event })),
      cost: { amount: 1.25, currency: "USD" },
    },
  };
}

/**
 * Writes the scenario's file into config/.e2e/ and returns its path. compose.e2e.yaml
 * mounts that one file into the stand-in's scenario folder.
 *
 * @returns {string}
 */
export function writeLongFeed() {
  mkdirSync(CONFIG_COPIES, { recursive: true });
  const path = join(CONFIG_COPIES, `${LONG_FEED}.json`);
  writeFileSync(path, `${JSON.stringify(longFeedScenario())}\n`);
  return path;
}

if (import.meta.main ?? process.argv[1] === import.meta.filename) {
  console.log(writeLongFeed());
}
