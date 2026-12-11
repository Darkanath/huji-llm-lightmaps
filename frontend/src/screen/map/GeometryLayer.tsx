import { memo } from "react";

import { LightMark, PortalMark, WallMark, type MarkPoint } from "../../design/components/Legend/marks";
import type { TraceLight, TracePoint, TraceSegment } from "../../trace/machine";

export type GeometryLayerProps = {
  /** What the trace has placed so far, in grid cells of the confirmed grid (CR-001). */
  walls: readonly TraceSegment[];
  portals: readonly TraceSegment[];
  lights: readonly TraceLight[];
  /** The side of one cell, in pixels of the image: what a grid cell is multiplied by. */
  cellSize: number;
  /** The geometry switch of the map header. */
  visible: boolean;
};

/** The bar across each end of a portal, as a share of a cell's side. */
const PORTAL_BAR_OF_CELL = 0.5;
/** A light source's marker, corner to corner, as a share of a cell's side. */
const LIGHT_OF_CELL = 0.5;

const inPixels = (point: TracePoint, cellSize: number): MarkPoint => ({
  x: point.x * cellSize,
  y: point.y * cellSize,
});

/*
 * One item each, memoised on the item itself: the trace keeps an item's object for as long
 * as it is on the map, so a frame that adds items draws only those (SC-007).
 */

const Wall = memo(function Wall({ item, cellSize }: { item: TraceSegment; cellSize: number }) {
  return <WallMark a={inPixels(item.a, cellSize)} b={inPixels(item.b, cellSize)} />;
});

const Portal = memo(function Portal({ item, cellSize }: { item: TraceSegment; cellSize: number }) {
  return (
    <PortalMark
      a={inPixels(item.a, cellSize)}
      b={inPixels(item.b, cellSize)}
      barLength={cellSize * PORTAL_BAR_OF_CELL}
    />
  );
});

const Light = memo(function Light({ item, cellSize }: { item: TraceLight; cellSize: number }) {
  return <LightMark position={inPixels(item.position, cellSize)} size={cellSize * LIGHT_OF_CELL} />;
});

/**
 * The traced geometry over the map (FR-045, R8): a group for the map's drawing, in pixels
 * of the image from its top-left corner, which is also the corner of the working image.
 * Each item is drawn with the legend's own mark (FR-010), over the mark's dark casing, in
 * the order received: walls beneath, then portals, then light sources. A light source is
 * its marker and nothing else (FR-098). Line widths are the marks' own and do not scale.
 *
 * Items are keyed by their place in the list, which never changes: a list only grows
 * until it is replaced whole, and the backend's ids are shown, not relied on.
 *
 * It says nothing: the status area states the counts, so the layer is hidden from
 * assistive technology.
 */
export function GeometryLayer({ walls, portals, lights, cellSize, visible }: GeometryLayerProps) {
  if (!visible || walls.length + portals.length + lights.length === 0) return null;
  return (
    <g aria-hidden="true" data-layer="geometry">
      {walls.map((item, index) => (
        <Wall key={index} item={item} cellSize={cellSize} />
      ))}
      {portals.map((item, index) => (
        <Portal key={index} item={item} cellSize={cellSize} />
      ))}
      {lights.map((item, index) => (
        <Light key={index} item={item} cellSize={cellSize} />
      ))}
    </g>
  );
}
