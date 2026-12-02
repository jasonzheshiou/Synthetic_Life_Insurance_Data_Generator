// main.js — entry point. The build inlines this bundle, `src/styles.css` and the
// gzipped sample bundle into one HTML file (see build.mjs / template.html).
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./app.js";

const container = document.getElementById("lie-root");
container.classList.add("lie-root");
createRoot(container).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
