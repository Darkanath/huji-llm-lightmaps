import styles from "./Legend.module.css";

/*
 * The three marks of traced geometry, as SVG pieces (FR-010). The map and the legend draw
 * the same ones, so a mark means the same thing in both. They are told apart by shape, not
 * by colour: a wall is one solid line; a portal is a dashed line with a bar across each
 * end; a light source is a diamond at its position, with no range (FR-098).
 *
 * An item that can still change (contract 1.1.0, `state: "provisional"`) has the shape of
 * its kind, in the same place and the same colour, and differs in its line or its fill: a
 * wall is a broken line, a portal a dotted one between its bars, a light source a hollow
 * diamond. An accepted item is drawn as above.
 *
 * Each piece is drawn in the coordinates of the <svg> it is placed in. Colours and line
 * widths come from the style file; the widths do not scale with the picture, so a line
 * keeps its width at any zoom. Every mark has a dark casing beneath its colour, so it
 * shows over any map.
 */

/** A point, in the user units of the surrounding <svg>. */
export type MarkPoint = { x: number; y: number };

/** Whether the item can still change. Left out, the mark is the accepted one. */
export type MarkState = "provisional" | "accepted";

export type WallMarkProps = { a: MarkPoint; b: MarkPoint; state?: MarkState | undefined };

export type PortalMarkProps = {
  a: MarkPoint;
  b: MarkPoint;
  /** Full length of the bar across each end, in user units. */
  barLength: number;
  state?: MarkState | undefined;
};

export type LightMarkProps = {
  position: MarkPoint;
  /** Width and height of the diamond, corner to corner, in user units. */
  size: number;
  state?: MarkState | undefined;
};

type Segment = { x1: number; y1: number; x2: number; y2: number };

const between = (a: MarkPoint, b: MarkPoint): Segment => ({ x1: a.x, y1: a.y, x2: b.x, y2: b.y });

/** The bar through `centre`, at a right angle to the direction a → b. */
function barAcross(centre: MarkPoint, a: MarkPoint, b: MarkPoint, barLength: number): Segment {
  const length = Math.hypot(b.x - a.x, b.y - a.y);
  // A portal of no length has no direction: its bar is drawn upright.
  const normal = length === 0 ? { x: 0, y: 1 } : { x: -(b.y - a.y) / length, y: (b.x - a.x) / length };
  const half = barLength / 2;
  return {
    x1: centre.x - normal.x * half,
    y1: centre.y - normal.y * half,
    x2: centre.x + normal.x * half,
    y2: centre.y + normal.y * half,
  };
}

export function WallMark({ a, b, state = "accepted" }: WallMarkProps) {
  const line = between(a, b);
  const colour = state === "provisional" ? `${styles.wall} ${styles.wallProvisional}` : styles.wall;
  return (
    <g data-shape="wall" data-state={state} className={styles.wallShape}>
      <line {...line} className={styles.casing} />
      <line {...line} className={colour} />
    </g>
  );
}

export function PortalMark({ a, b, barLength, state = "accepted" }: PortalMarkProps) {
  const dash = between(a, b);
  const along = state === "provisional" ? styles.portalDots : styles.portalDash;
  const bars = [barAcross(a, a, b, barLength), barAcross(b, a, b, barLength)];
  return (
    <g data-shape="portal" data-state={state} className={styles.portalShape}>
      {/* Every casing first, so that none covers a coloured line. */}
      <line {...dash} data-part="dash" className={styles.casing} />
      {bars.map((bar, index) => (
        <line key={index} {...bar} data-part="bar" className={styles.casing} />
      ))}
      <line {...dash} data-part="dash" className={`${styles.portal} ${along}`} />
      {bars.map((bar, index) => (
        <line key={index} {...bar} data-part="bar" className={styles.portal} />
      ))}
    </g>
  );
}

export function LightMark({ position, size, state = "accepted" }: LightMarkProps) {
  const hollow = state === "provisional";
  const half = size / 2;
  const { x, y } = position;
  const diamond = `${x},${y - half} ${x + half},${y} ${x},${y + half} ${x - half},${y}`;
  return (
    <g data-shape="light" data-state={state}>
      <polygon points={diamond} className={hollow ? styles.lightCasingHollow : styles.lightCasing} />
      <polygon points={diamond} className={hollow ? styles.lightHollow : styles.light} />
    </g>
  );
}
