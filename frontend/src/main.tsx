import React from "react";
import ReactDOM from "react-dom/client";
import { App } from "./app/App";
import "@fontsource-variable/geist";
import "@fontsource-variable/jetbrains-mono";
import "./styles.css";
import "./brand.css";
import "./design.css";
import "./refinement.css";
import "./diagnostics.css";
import "./workstation.css";
import "./readability.css";
import "./workspace-polish.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
