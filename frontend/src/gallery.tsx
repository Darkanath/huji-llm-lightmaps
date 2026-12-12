// The component gallery page (FR-063): design/gallery/Gallery.tsx, mounted.
import "@fontsource-variable/inter";
import "@fontsource-variable/space-grotesk";

import "./design/tokens.css";
import "./design/base.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { Gallery } from "./design/gallery/Gallery";

// Dark until the switch says otherwise; set before the first paint.
document.documentElement.setAttribute("data-theme", "dark");

const root = document.getElementById("root");
if (root !== null) {
  createRoot(root).render(
    <StrictMode>
      <Gallery />
    </StrictMode>,
  );
}
