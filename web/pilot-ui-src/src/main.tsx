import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { createLiveAdapter } from "./api/liveAdapter";
import PilotAuthGate from "./auth/PilotAuthGate";
import "./styles.css";

const mount = document.getElementById("root");
if (!mount) throw new Error("App root element was not found.");

const api = createLiveAdapter();
createRoot(mount).render(<React.StrictMode><PilotAuthGate><App api={api} /></PilotAuthGate></React.StrictMode>);