import type { MapViewState } from "../../workspace/state";

/*
 * The arithmetic of zoom and pan (FR-009; research R8): which part of the image the map
 * area shows. Pure: sizes in, numbers out. A zoom of 100 is one pixel of the image on one
 * pixel of the screen, as the contract defines `max_zoom_percent`; "fit" is the zoom at
 * which the whole image is in the area, and the range runs from there to the largest zoom.
 *
 * The state holds what the user asked for (`MapViewState`); what is drawn is that, held
 * inside the limits for the image and the area as they are now (`ShownView`). The limits
 * depend on the size of the area, so they are applied here and never stored.
 */

export interface Size {
  readonly width: number;
  readonly height: number;
}

/** What the area shows: the zoom, and the point of the image at the middle of the area. */
export interface ShownView {
  /** The whole image is in the area, at the fitted zoom. */
  readonly fitted: boolean;
  readonly zoomPercent: number;
  readonly centre: { readonly x: number; readonly y: number };
}

/** What one press of a zoom button, or of the plus or minus key, multiplies the zoom by. */
export const ZOOM_STEP = 1.5;

const PERCENT = 100;

const hasSize = (size: Size | null): size is Size => size !== null && size.width > 0 && size.height > 0;

/** The zoom at which the whole image is in the area, touching it along one side at least. */
export function fitZoomPercent(image: Size, area: Size): number {
  return Math.min(area.width / image.width, area.height / image.height) * PERCENT;
}

/**
 * The largest zoom: the configured one, or the fitted one for an image so small that it
 * already fits above that. The range is never empty.
 */
export function largestZoomPercent(image: Size, area: Size, configuredMax: number): number {
  return Math.max(configuredMax, fitZoomPercent(image, area));
}

/** A centre held where the area stays inside the image; the middle along a side it overhangs. */
function heldCentre(x: number, y: number, zoomPercent: number, image: Size, area: Size) {
  const scale = zoomPercent / PERCENT;
  const along = (value: number, imageSide: number, areaSide: number): number => {
    const half = areaSide / scale / 2;
    return half * 2 >= imageSide ? imageSide / 2 : Math.min(Math.max(value, half), imageSide - half);
  };
  return { x: along(x, image.width, area.width), y: along(y, image.height, area.height) };
}

/**
 * What is drawn for the view the state holds: the zoom held between the fitted and the
 * largest, the centre held inside the image. A zoom at or below the fitted one is the
 * fitted view. Null while the area or the image has no size: nothing can be worked out,
 * and the whole image is drawn.
 */
export function shownView(
  view: MapViewState,
  image: Size,
  area: Size | null,
  configuredMax: number,
): ShownView | null {
  if (!hasSize(area) || !hasSize(image)) return null;
  const fit = fitZoomPercent(image, area);
  if (view.mode === "fit" || view.zoomPercent <= fit) {
    return { fitted: true, zoomPercent: fit, centre: { x: image.width / 2, y: image.height / 2 } };
  }
  const zoomPercent = Math.min(view.zoomPercent, largestZoomPercent(image, area, configuredMax));
  return {
    fitted: false,
    zoomPercent,
    centre: heldCentre(view.centre.x, view.centre.y, zoomPercent, image, area),
  };
}

/**
 * The drawing's `viewBox`, in pixels of the image. Fitted, or not yet known, it is the
 * whole image, which the drawing fits into its area itself. Zoomed, it is the part the
 * area shows, with the area's own proportions.
 */
export function viewBoxOf(shown: ShownView | null, image: Size, area: Size | null): string {
  if (shown === null || shown.fitted || !hasSize(area)) return `0 0 ${image.width} ${image.height}`;
  const scale = shown.zoomPercent / PERCENT;
  const width = area.width / scale;
  const height = area.height / scale;
  return `${shown.centre.x - width / 2} ${shown.centre.y - height / 2} ${width} ${height}`;
}

/** The view at another zoom about the same centre; fitted when that is all it comes to. */
function zoomedTo(
  shown: ShownView,
  zoomPercent: number,
  image: Size,
  area: Size,
  configuredMax: number,
): MapViewState {
  const held = Math.min(zoomPercent, largestZoomPercent(image, area, configuredMax));
  if (held <= fitZoomPercent(image, area)) return { mode: "fit" };
  return { mode: "manual", zoomPercent: held, centre: heldCentre(shown.centre.x, shown.centre.y, held, image, area) };
}

/** One step in, about the same centre, never beyond the largest zoom. */
export function zoomedIn(shown: ShownView, image: Size, area: Size, configuredMax: number): MapViewState {
  return zoomedTo(shown, shown.zoomPercent * ZOOM_STEP, image, area, configuredMax);
}

/** One step out; back at the fitted zoom the view is fitted again. */
export function zoomedOut(shown: ShownView, image: Size, area: Size, configuredMax: number): MapViewState {
  return zoomedTo(shown, shown.zoomPercent / ZOOM_STEP, image, area, configuredMax);
}

/** A turn of the wheel of this much, in pixels, is one step of zoom; no event counts for more. */
const WHEEL_NOTCH = 100;
/** `WheelEvent.deltaMode` when the turn is counted in pixels. */
const DELTA_PIXEL = 0;

/**
 * What a turn of the wheel multiplies the zoom by: away from the user (a negative turn)
 * zooms in. One notch of a mouse wheel is one step; a pinch on a trackpad sends many small
 * turns, each a small part of a step. A turn counted in lines or pages is one step.
 */
export function wheelZoomFactor(deltaY: number, deltaMode: number): number {
  if (deltaY === 0) return 1;
  const steps = deltaMode === DELTA_PIXEL ? Math.max(-1, Math.min(1, deltaY / WHEEL_NOTCH)) : Math.sign(deltaY);
  return ZOOM_STEP ** -steps;
}

/**
 * The view with the zoom multiplied by `factor`, about a point of the area (in its pixels,
 * from its top-left corner): the point of the image under it stays under it, as far as the
 * edges of the image allow. Held between the fitted and the largest zoom. Null when nothing
 * changes.
 */
export function zoomedAt(
  shown: ShownView | null,
  factor: number,
  point: { readonly x: number; readonly y: number },
  image: Size,
  area: Size | null,
  configuredMax: number,
): MapViewState | null {
  if (shown === null || !hasSize(area)) return null;
  const zoomPercent = Math.min(shown.zoomPercent * factor, largestZoomPercent(image, area, configuredMax));
  if (zoomPercent === shown.zoomPercent) return null;
  if (zoomPercent <= fitZoomPercent(image, area)) return shown.fitted ? null : { mode: "fit" };
  // Where the pointer is from the middle of the area, on the screen; and under it, in the image.
  const fromMiddle = { x: point.x - area.width / 2, y: point.y - area.height / 2 };
  const before = shown.zoomPercent / PERCENT;
  const after = zoomPercent / PERCENT;
  const under = { x: shown.centre.x + fromMiddle.x / before, y: shown.centre.y + fromMiddle.y / before };
  return {
    mode: "manual",
    zoomPercent,
    centre: heldCentre(under.x - fromMiddle.x / after, under.y - fromMiddle.y / after, zoomPercent, image, area),
  };
}

export function canZoomIn(shown: ShownView | null, image: Size, area: Size | null, configuredMax: number): boolean {
  return shown !== null && hasSize(area) && shown.zoomPercent < largestZoomPercent(image, area, configuredMax);
}

export function canZoomOut(shown: ShownView | null): boolean {
  return shown !== null && !shown.fitted;
}

/**
 * The view moved by a distance on the screen, in its pixels: right and down show what lies
 * to the right and below. Null when nothing moved (a fitted view, an edge already reached),
 * so that the caller leaves the event to the page.
 */
export function moved(
  shown: ShownView | null,
  dx: number,
  dy: number,
  image: Size,
  area: Size | null,
): MapViewState | null {
  if (shown === null || shown.fitted || !hasSize(area)) return null;
  const scale = shown.zoomPercent / PERCENT;
  const centre = heldCentre(
    shown.centre.x + dx / scale,
    shown.centre.y + dy / scale,
    shown.zoomPercent,
    image,
    area,
  );
  if (centre.x === shown.centre.x && centre.y === shown.centre.y) return null;
  return { mode: "manual", zoomPercent: shown.zoomPercent, centre };
}
