// The names of the tokens the gallery shows. Names only: the values are read from the page,
// so the gallery can never disagree with tokens.css.

export const COLOUR_GROUPS: { title: string; names: string[] }[] = [
  { title: "Surfaces", names: ["bg", "bar", "panel", "raised", "field-bg"] },
  { title: "Edges", names: ["line", "edge", "border-control"] },
  { title: "Text", names: ["text", "text-muted", "text-faint", "accent-text"] },
  {
    title: "Fills",
    names: ["accent", "on-accent", "accent-hover", "accent-bg", "step-done", "on-step-done"],
  },
  {
    title: "Status tones",
    names: [
      "success-text",
      "success-bg",
      "info-text",
      "info-bg",
      "warning-text",
      "warning-bg",
      "error-text",
      "error-bg",
    ],
  },
  { title: "Map", names: ["map-surface", "map-casing", "map-grid", "wall", "portal", "light"] },
  { title: "Overlay", names: ["scrim"] },
];

export const FONT_SIZES = ["xs", "sm", "base", "md", "lg", "xl"];
export const FONT_WEIGHTS = ["regular", "medium", "semibold", "bold"];
export const FONT_FAMILIES = ["text", "heading", "mono"];
export const SPACES = ["0-5", "1", "2", "3", "3-5", "4", "5", "6", "8", "10", "12"];
export const RADII = ["sm", "md", "lg", "pill", "round"];
