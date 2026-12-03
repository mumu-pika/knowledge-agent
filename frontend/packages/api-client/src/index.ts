export type ClientMode = "web" | "desktop";
import type { AnswerResponse, CitationSummary, ConversationResponse, MessageResponse, SourceResponse } from "./contracts";
export type Citation = CitationSummary;
export type Answer = AnswerResponse;
export type Conversation = ConversationResponse;
export type Message = MessageResponse;
export type Source = SourceResponse;

type Fetcher = (url: string, init?: RequestInit) => Promise<Response>;

const questionErrorCodes = [
  "deadline_exceeded", "service_unavailable", "model_output_invalid",
  "request_in_progress", "previous_request_failed",
] as const;

export class QuestionRequestError extends Error {
  constructor(status: number, public readonly code?: typeof questionErrorCodes[number]) {
    super(`Request failed (${status})`);
    this.name = "QuestionRequestError";
  }
}

export class ApiClient {
  private token: string | null = null;
  private csrf: string | null = null;
  private userId: string | null = null;

  constructor(private readonly baseUrl: string, private readonly mode: ClientMode,
              private readonly fetcher: Fetcher = (url, init) => globalThis.fetch(url, init)) {}

  isAuthenticated(): boolean { return this.userId !== null; }
  getUserId(): string | null { return this.userId; }

  clearSession(): void {
    this.token = null;
    this.csrf = null;
    this.userId = null;
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers: Record<string, string> = { ...(init.body ? { "Content-Type": "application/json" } : {}) };
    if (this.mode === "desktop" && this.token) headers.Authorization = `Bearer ${this.token}`;
    if (this.mode === "web" && this.csrf && init.method && !["GET", "HEAD"].includes(init.method)) {
      headers["X-CSRF-Token"] = this.csrf;
    }
    const response = await this.fetcher(`${this.baseUrl.replace(/\/$/, "")}${path}`, {
      ...init, credentials: this.mode === "web" ? "include" : "omit",
      headers: { ...headers, ...(init.headers as Record<string, string> | undefined) },
    });
    if (response.status === 401) this.clearSession();
    if (!response.ok) {
      if (path === "/api/questions" && [409, 502, 503].includes(response.status)) {
        const payload: { detail?: unknown } | null = await response.json().catch(() => null);
        const code = questionErrorCodes.find((candidate) => candidate === payload?.detail);
        throw new QuestionRequestError(response.status, code);
      }
      throw new Error(`Request failed (${response.status})`);
    }
    if (response.status === 204) return undefined as T;
    return response.json() as Promise<T>;
  }

  async login(tenantId: string, username: string, password: string): Promise<void> {
    const result = await this.request<{ user_id: string; access_token?: string; csrf_token?: string }>(
      "/api/auth/login", { method: "POST", body: JSON.stringify({
        tenant_id: tenantId, username, password, client: this.mode,
      }) },
    );
    this.userId = result.user_id;
    this.token = result.access_token ?? null;
    this.csrf = result.csrf_token ?? null;
  }

  async restoreSession(): Promise<boolean> {
    if (this.mode === "desktop") return false;
    try {
      const result = await this.request<{ user_id: string; csrf_token: string }>("/api/auth/session");
      this.userId = result.user_id;
      this.csrf = result.csrf_token;
      return true;
    } catch {
      this.clearSession();
      return false;
    }
  }

  async logout(): Promise<void> {
    try { await this.request("/api/auth/logout", { method: "POST" }); }
    finally { this.clearSession(); }
  }

  listConversations(before?: string): Promise<Conversation[]> {
    return this.request(`/api/conversations?limit=50${before ? `&before=${encodeURIComponent(before)}` : ""}`);
  }
  createConversation(title: string): Promise<Conversation> {
    return this.request("/api/conversations", { method: "POST", body: JSON.stringify({ title }) });
  }
  renameConversation(conversationId: string, title: string): Promise<Conversation> {
    return this.request(`/api/conversations/${encodeURIComponent(conversationId)}`, {
      method: "PATCH", body: JSON.stringify({ title }),
    });
  }
  deleteConversation(conversationId: string): Promise<void> {
    return this.request(`/api/conversations/${encodeURIComponent(conversationId)}`, { method: "DELETE" });
  }
  listMessages(conversationId: string, before?: string): Promise<Message[]> {
    return this.request(`/api/conversations/${encodeURIComponent(conversationId)}/messages?limit=50${before ? `&before=${encodeURIComponent(before)}` : ""}`);
  }
  ask(conversationId: string, question: string, requestId?: string): Promise<Answer> {
    return this.request("/api/questions", { method: "POST", body: JSON.stringify({
      conversation_id: conversationId, question, request_id: requestId,
    }) });
  }
  source(chunkId: string): Promise<Source> {
    return this.request(`/api/sources/${encodeURIComponent(chunkId)}`);
  }
  feedback(runId: string, useful: boolean): Promise<{ id: string }> {
    return this.request(`/api/runs/${encodeURIComponent(runId)}/feedback`, {
      method: "POST", body: JSON.stringify({ useful }),
    });
  }
}
