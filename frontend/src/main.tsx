// The workspace page: one controller for the life of the page, and the screen over it.
import "@fontsource-variable/inter";
import "@fontsource-variable/space-grotesk";

import "./design/tokens.css";
import "./design/base.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { Workspace } from "./screen/Workspace";
import { createController } from "./workspace/controller";

const controller = createController();
// Never rejects: a failure becomes a state the screen shows, with Retry.
void controller.start();

const root = document.getElementById("root");
if (root === null) throw new Error("index.html has no #root element");

createRoot(root).render(
  <StrictMode>
    <Workspace controller={controller} />
  </StrictMode>,
);
