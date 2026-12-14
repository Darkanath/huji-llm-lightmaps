import { memo } from "react";

import { LightMark, PortalMark, WallMark, type MarkPoint } from "../../design/components/Legend/marks";
import type { TraceLight, TracePoint, TraceSegment } from "../../trace/machine";

export type GeometryLayerProps = {
  /** The items on the map now, in grid cells of the confirmed grid (CR-001). */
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
 * One item each, memoised on the item itself: the trace keeps an item's object until the
 * item changes, so a frame draws only the items it adds or changes (SC-007).
 */

const Wall = memo(function Wall({ item, cellSize }: { item: TraceSegment; cellSize: number }) {
  return <WallMark a={inPixels(item.a, cellSize)} b={inPixels(item.b, cellSize)} state={item.state} />;
});

const Portal = memo(function Portal({ item, cellSize }: { item: TraceSegment; cellSize: number }) {
  return (
    <PortalMark
      a={inPixels(item.a, cellSize)}
      b={inPixels(item.b, cellSize)}
      barLength={cellSize * PORTAL_BAR_OF_CELL}
      state={item.state}
    />
  );
});

const Light = memo(function Light({ item, cellSize }: { item: TraceLight; cellSize: number }) {
  return (
    <LightMark
      position={inPixels(item.position, cellSize)}
      size={cellSize * LIGHT_OF_CELL}
      state={item.state}
    />
  );
});

/**
 * A key for each item of a list: its identifier. An identifier met a second time in the same
 * list is given its count as well, so that two items that share one are both drawn.
 */
function keysOf(items: readonly { id: string }[]): string[] {
  const met = new Map<string, number>();
  return items.map(({ id }) => {
    const times = met.get(id) ?? 0;
    met.set(id, times + 1);
    return times === 0 ? id : `${id}#${times}`;
  });
}

/**
 * The traced geometry over the map (FR-045, R8): a group for the map's drawing, in pixels
 * of the image from its top-left corner, which is also the corner of the working image.
 * Each item is drawn with the legend's own mark (FR-010), over the mark's dark casing, in
 * the order received: walls beneath, then portals, then light sources. A light source is
 * its marker and nothing else (FR-098). Line widths are the marks' own and do not scale.
 *
 * Each item is drawn in the look of its state: accepted, or still able to change (contract
 * 1.1.0). Items are keyed by identifier, since an item can be changed in place and can leave
 * the map: an item that only moves or is accepted keeps its element, and so do the items
 * after one that leaves.
 *
 * It says nothing: the status area states the counts, so the layer is hidden from
 * assistive technology.
 */
export function GeometryLayer({ walls, portals, lights, cellSize, visible }: GeometryLayerProps) {
  if (!visible || walls.length + portals.length + lights.length === 0) return null;
  const wallKeys = keysOf(walls);
  const portalKeys = keysOf(portals);
  const lightKeys = keysOf(lights);
  return (
    <g aria-hidden="true" data-layer="geometry">
      {walls.map((item, index) => (
        <Wall key={wallKeys[index]} item={item} cellSize={cellSize} />
      ))}
      {portals.map((item, index) => (
        <Portal key={portalKeys[index]} item={item} cellSize={cellSize} />
      ))}
      {lights.map((item, index) => (
        <Light key={lightKeys[index]} item={item} cellSize={cellSize} />
      ))}
    </g>
  );
}
