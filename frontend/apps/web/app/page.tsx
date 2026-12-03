"use client";
import { useMemo } from "react";
import { ApiClient } from "@knowledge-agent/api-client";
import { KnowledgeApp } from "@knowledge-agent/ui";
export default function Page() {
  const api = useMemo(() => new ApiClient(process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000", "web"), []);
  const demoCredentials = process.env.NEXT_PUBLIC_DEMO_LOGIN === "true"
    ? { tenant: "acme", username: "admin", password: "123456" }
    : undefined;
  return <KnowledgeApp api={api} mode="web" demoCredentials={demoCredentials} />;
}
