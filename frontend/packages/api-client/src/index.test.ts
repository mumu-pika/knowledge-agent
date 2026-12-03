import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "./index";

afterEach(() => vi.unstubAllGlobals());

describe("ApiClient authorization", () => {
  it("calls the browser fetch with its global receiver", async () => {
    const browserFetch = function (this: typeof globalThis) {
      if (this !== globalThis) throw new TypeError("Illegal invocation");
      return Promise.resolve(new Response(JSON.stringify({ user_id: "admin1", csrf_token: "csrf" }), {
        status: 200, headers: { "content-type": "application/json" },
      }));
    };
    vi.stubGlobal("fetch", browserFetch);
    const api = new ApiClient("http://localhost:8000", "web");
    await api.login("demo", "admin1", "123456");
    expect(api.isAuthenticated()).toBe(true);
  });

  it("keeps desktop token in memory and sends it on questions", async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fakeFetch = async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      return new Response(JSON.stringify(calls.length === 1
        ? { user_id: "alice", access_token: "short-lived" }
        : { run_id: "run", status: "answered", answer: "500元", citations: [] }),
        { status: 200, headers: { "content-type": "application/json" } });
    };
    const api = new ApiClient("https://knowledge.internal", "desktop", fakeFetch);
    await api.login("acme", "alice", "secret");
    await api.ask("chat", "上限？");
    expect(calls[1].init?.headers).toMatchObject({ Authorization: "Bearer short-lived" });
    api.clearSession();
    expect(api.isAuthenticated()).toBe(false);
  });

  it("uses browser credentials and csrf without exposing a bearer token", async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fakeFetch = async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      return new Response(JSON.stringify(calls.length === 1
        ? { user_id: "alice", csrf_token: "csrf-value" }
        : { id: "chat", title: "Mine" }),
        { status: 200, headers: { "content-type": "application/json" } });
    };
    const api = new ApiClient("https://knowledge.internal", "web", fakeFetch);
    await api.login("acme", "alice", "secret");
    await api.createConversation("Mine");
    expect(calls[1].init?.credentials).toBe("include");
    expect(calls[1].init?.headers).toMatchObject({ "X-CSRF-Token": "csrf-value" });
    expect(calls[1].init?.headers).not.toHaveProperty("Authorization");
  });

  it("renames and deletes a conversation with csrf and accepts an empty delete response", async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fakeFetch = async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      if (calls.length === 1) return new Response(JSON.stringify({ user_id: "alice", csrf_token: "csrf-value" }), { status: 200 });
      if (calls.length === 2) return new Response(JSON.stringify({ id: "chat", title: "新标题" }), { status: 200 });
      return new Response(null, { status: 204 });
    };
    const api = new ApiClient("https://knowledge.internal", "web", fakeFetch);
    await api.login("acme", "alice", "secret");
    expect(await api.renameConversation("chat", "新标题")).toEqual({ id: "chat", title: "新标题" });
    await expect(api.deleteConversation("chat")).resolves.toBeUndefined();
    expect(calls[1]).toMatchObject({ url: "https://knowledge.internal/api/conversations/chat", init: { method: "PATCH", credentials: "include" } });
    expect(calls[1].init?.headers).toMatchObject({ "X-CSRF-Token": "csrf-value" });
    expect(calls[2]).toMatchObject({ url: "https://knowledge.internal/api/conversations/chat", init: { method: "DELETE", credentials: "include" } });
    expect(calls[2].init?.headers).toMatchObject({ "X-CSRF-Token": "csrf-value" });
  });

  it.each([
    [503, "deadline_exceeded"],
    [503, "service_unavailable"],
    [502, "model_output_invalid"],
    [409, "request_in_progress"],
    [409, "previous_request_failed"],
  ])("retains the question failure code for HTTP %i %s", async (status, detail) => {
    const api = new ApiClient("https://knowledge.internal", "web", async () =>
      Response.json({ detail }, { status }));
    await expect(api.ask("chat", "上限？", "request-1")).rejects.toMatchObject({ code: detail });
  });
});
