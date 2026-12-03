import React from "react";
import { createRoot } from "react-dom/client";
import { fetch } from "@tauri-apps/plugin-http";
import { ApiClient } from "@knowledge-agent/api-client";
import { KnowledgeApp } from "@knowledge-agent/ui";
import "@knowledge-agent/ui/styles.css";

const apiUrl = import.meta.env.VITE_API_URL || "http://localhost:8000";
const api = new ApiClient(apiUrl, "desktop", fetch);
const demoCredentials = import.meta.env.VITE_DEMO_LOGIN === "true"
  ? { tenant: "acme", username: "admin", password: "123456" }
  : undefined;
createRoot(document.getElementById("root")!).render(<React.StrictMode><KnowledgeApp api={api} mode="desktop" demoCredentials={demoCredentials} /></React.StrictMode>);
