// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { QuestionRequestError, type ApiClient } from "@knowledge-agent/api-client";
import { KnowledgeApp } from "./index";

afterEach(() => {
  cleanup();
  localStorage.removeItem("knowledge-agent-theme");
});

describe("KnowledgeApp", () => {
  it("shows a top-level service message when login cannot reach the backend", async () => {
    const api = {
      restoreSession: async () => false,
      login: async () => { throw new TypeError("Failed to fetch"); },
    } as unknown as ApiClient;
    render(<KnowledgeApp api={api} mode="web" demoCredentials={{ tenant: "demo", username: "admin1", password: "123456" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "登录" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("无法连接到服务，请确认后端已启动，然后重试。");
    expect(alert.classList.contains("ka-login-alert")).toBe(true);
    expect(alert.closest("form")).toBeNull();
  });

  it("explains invalid login credentials without showing an HTTP status", async () => {
    const api = {
      restoreSession: async () => false,
      login: async () => { throw new Error("Request failed (401)"); },
    } as unknown as ApiClient;
    render(<KnowledgeApp api={api} mode="desktop" demoCredentials={{ tenant: "demo", username: "admin1", password: "123456" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "登录" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("企业标识、用户名或密码有误，请检查后重试。");
    expect(alert.closest("form")).not.toBeNull();
  });

  it("prefills login only when demo credentials are provided", async () => {
    const api = {
      restoreSession: async () => false,
    } as unknown as ApiClient;
    const { unmount } = render(<KnowledgeApp api={api} mode="web" demoCredentials={{ tenant: "demo", username: "admin1", password: "123456" }} />);
    expect((await screen.findByLabelText("企业标识") as HTMLInputElement).value).toBe("demo");
    expect((screen.getByLabelText("用户名") as HTMLInputElement).value).toBe("admin1");
    expect((screen.getByLabelText("密码") as HTMLInputElement).value).toBe("123456");
    unmount();

    render(<KnowledgeApp api={api} mode="desktop" />);
    expect((await screen.findByLabelText("企业标识") as HTMLInputElement).value).toBe("");
    expect((screen.getByLabelText("用户名") as HTMLInputElement).value).toBe("");
    expect((screen.getByLabelText("密码") as HTMLInputElement).value).toBe("");
  });

  it("toggles password visibility without submitting the login form", async () => {
    let loginAttempts = 0;
    const api = {
      restoreSession: async () => false,
      login: async () => { loginAttempts++; throw new Error("Request failed (401)"); },
    } as unknown as ApiClient;
    render(<KnowledgeApp api={api} mode="web" demoCredentials={{ tenant: "demo", username: "admin1", password: "sample" }} />);

    const password = await screen.findByLabelText<HTMLInputElement>("密码");
    expect(password.type).toBe("password");
    const toggle = screen.getByRole("button", { name: "显示密码" });
    expect(toggle.textContent).toBe("");
    fireEvent.click(toggle);
    expect(password.type).toBe("text");
    expect(password.value).toBe("sample");
    fireEvent.click(screen.getByRole("button", { name: "隐藏密码" }));
    expect(password.type).toBe("password");
    expect(password.value).toBe("sample");
    expect(loginAttempts).toBe(0);

    fireEvent.click(screen.getByRole("button", { name: "显示密码" }));
    fireEvent.click(screen.getByRole("button", { name: "登录" }));
    await screen.findByRole("alert");
    expect(password.type).toBe("password");
    expect(loginAttempts).toBe(1);
  });

  it("restores a saved theme without submitting the login form", async () => {
    let loginAttempts = 0;
    const api = {
      restoreSession: async () => false,
      login: async () => { loginAttempts++; },
    } as unknown as ApiClient;
    const props = { api, mode: "web" as const, demoCredentials: { tenant: "demo", username: "admin1", password: "sample" } };
    const { unmount } = render(<KnowledgeApp {...props} />);
    fireEvent.click(await screen.findByRole("button", { name: "切换深色主题" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(loginAttempts).toBe(0);
    unmount();

    render(<KnowledgeApp {...props} />);
    expect(await screen.findByRole("button", { name: "切换浅色主题" })).toBeTruthy();
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("lets a desktop user log in and submit a question", async () => {
    const api = {
      restoreSession: async () => false,
      login: async () => undefined,
      listConversations: async () => [],
      createConversation: async () => ({ id: "chat", title: "新会话" }),
      ask: async () => ({ run_id: "run", status: "answered", answer: "上限500元。", citations: [] }),
      source: async () => { throw new Error("unused"); },
      feedback: async () => ({ id: "feedback" }),
      clearSession: () => undefined,
      logout: async () => undefined,
      listMessages: async () => [],
    } as unknown as ApiClient;
    render(<KnowledgeApp api={api} mode="desktop" />);
    fireEvent.change(await screen.findByLabelText("企业标识"), { target: { value: "acme" } });
    fireEvent.change(screen.getByLabelText("用户名"), { target: { value: "alice" } });
    fireEvent.change(screen.getByLabelText("密码"), { target: { value: "secret" } });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));
    await screen.findByPlaceholderText("输入你的问题…");
    fireEvent.change(screen.getByPlaceholderText("输入你的问题…"), { target: { value: "住宿上限？" } });
    fireEvent.click(screen.getByRole("button", { name: "发送问题" }));
    await waitFor(() => expect(screen.getByText("上限500元。" )).toBeTruthy());
  });

  it("renders history source summaries without fetching every source", async () => {
    let sourceCalls = 0;
    const api = {
      restoreSession: async () => false,
      login: async () => undefined,
      listConversations: async () => [{ id: "chat", title: "差旅制度" }],
      listMessages: async () => [{ id: "message", role: "assistant", content: "上限500元。",
        citations: ["chunk"], sources: [{ chunk_id: "chunk", document_id: "hotel",
          version_id: "v1", title: "差旅制度" }] }],
      source: async () => { sourceCalls += 1; throw new Error("unused"); },
      isAuthenticated: () => true,
    } as unknown as ApiClient;
    render(<KnowledgeApp api={api} mode="desktop" />);
    fireEvent.change(await screen.findByLabelText("企业标识"), { target: { value: "acme" } });
    fireEvent.change(screen.getByLabelText("用户名"), { target: { value: "alice" } });
    fireEvent.change(screen.getByLabelText("密码"), { target: { value: "secret" } });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));
    fireEvent.click(await screen.findByRole("button", { name: "差旅制度" }));
    await screen.findByText("上限500元。");
    expect(sourceCalls).toBe(0);
  });

  it("replaces previously loaded source text when another citation is unavailable", async () => {
    const citations = ["available", "revoked"].map((id) => ({
      chunk_id: id, document_id: id, version_id: "v1", title: id === "available" ? "差旅规定" : "报销标准",
    }));
    const api = {
      restoreSession: async () => true,
      listConversations: async () => [{ id: "chat", title: "制度问答" }],
      listMessages: async () => [{ id: "message", role: "assistant", content: "已有回答", sources: citations }],
      source: async (id: string) => {
        if (id === "revoked") throw new Error("Request failed (404)");
        return { ...citations[0], ordinal: 0, content: "此前授权的文档内容" };
      },
      isAuthenticated: () => true,
    } as unknown as ApiClient;
    render(<KnowledgeApp api={api} mode="desktop" />);
    fireEvent.click(await screen.findByRole("button", { name: "制度问答" }));
    fireEvent.click(await screen.findByRole("button", { name: "1. 差旅规定" }));
    await screen.findByText("此前授权的文档内容");
    const revokedCitation = screen.getByRole("button", { name: "2. 报销标准" });
    fireEvent.click(revokedCitation);
    expect((await screen.findByRole("alert")).textContent).toBe("该引用已不可访问。");
    expect(screen.queryByText("此前授权的文档内容")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "关闭来源" }));
    expect(document.activeElement).toBe(revokedCitation);
    expect(screen.getByText("已有回答")).toBeTruthy();
  });

  it("sends with Enter and keeps Shift+Enter for a new line", async () => {
    const questions: string[] = [];
    const api = {
      restoreSession: async () => false,
      login: async () => undefined,
      listConversations: async () => [],
      createConversation: async () => ({ id: "chat", title: "新会话" }),
      ask: async (_id: string, question: string) => {
        questions.push(question);
        return { run_id: "run", status: "answered", answer: "已回答", citations: [] };
      },
      isAuthenticated: () => true,
    } as unknown as ApiClient;
    render(<KnowledgeApp api={api} mode="desktop" />);
    fireEvent.change(await screen.findByLabelText("企业标识"), { target: { value: "demo" } });
    fireEvent.change(screen.getByLabelText("用户名"), { target: { value: "admin1" } });
    fireEvent.change(screen.getByLabelText("密码"), { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));
    const input = await screen.findByRole("textbox", { name: "问题" });
    fireEvent.change(input, { target: { value: "第一行\n第二行" } });
    fireEvent.keyDown(input, { key: "Enter", shiftKey: true });
    expect(questions).toEqual([]);
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(questions).toEqual(["第一行\n第二行"]));
  });

  it.each([
    ["gateway timeout", new Error("Request failed (504)"), true],
    ["confirmed run timeout", new QuestionRequestError(503, "deadline_exceeded"), false],
  ])("retries after a %s in the same conversation without duplicating the message", async (_, error, reuseKey) => {
    const requests: Array<{ id: string; question: string; key: string }> = [];
    const api = {
      restoreSession: async () => true,
      listConversations: async () => [],
      createConversation: async () => ({ id: "chat", title: "新会话" }),
      ask: async (id: string, question: string, key: string) => {
        requests.push({ id, question, key });
        if (requests.length === 1) throw error;
        return { run_id: "run", status: "insufficient_evidence", answer: "需要更多资料。", citations: [] };
      },
      isAuthenticated: () => true,
    } as unknown as ApiClient;
    render(<KnowledgeApp api={api} mode="desktop" />);
    const input = await screen.findByRole<HTMLTextAreaElement>("textbox", { name: "问题" });
    fireEvent.change(input, { target: { value: "报销标准是什么？" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect((await screen.findByRole("alert")).textContent).toContain("请求超时");
    expect(input.value).toBe("报销标准是什么？");
    fireEvent.keyDown(input, { key: "Enter" });
    await screen.findByText("证据不足");
    expect(requests).toHaveLength(2);
    expect(requests[1]).toMatchObject({ id: requests[0].id, question: requests[0].question });
    expect(requests[1].key === requests[0].key).toBe(reuseKey);
    expect(screen.getAllByText("报销标准是什么？", { selector: "article p" })).toHaveLength(1);
  });

  it("clears another account's draft and conversation when asking expires the session", async () => {
    let authenticated = true;
    let firstAccount = true;
    const api = {
      restoreSession: async () => true,
      listConversations: async () => firstAccount ? [{ id: "old", title: "旧账号对话" }] : [],
      listMessages: async () => [],
      login: async () => { authenticated = true; firstAccount = false; },
      ask: async () => { authenticated = false; throw new Error("Request failed (401)"); },
      isAuthenticated: () => authenticated,
    } as unknown as ApiClient;
    render(<KnowledgeApp api={api} mode="web" demoCredentials={{ tenant: "new", username: "user", password: "sample" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "旧账号对话" }));
    const input = screen.getByRole("textbox", { name: "问题" });
    fireEvent.change(input, { target: { value: "之前账号的问题" } });
    await waitFor(() => expect(screen.getByRole<HTMLButtonElement>("button", { name: "发送问题" }).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "发送问题" }));
    fireEvent.click(await screen.findByRole("button", { name: "登录" }));
    expect((await screen.findByRole<HTMLTextAreaElement>("textbox", { name: "问题" })).value).toBe("");
    expect(screen.queryByRole("button", { name: "旧账号对话" })).toBeNull();
  });

  it("closes the history menu on Escape or outside click and toggles the sidebar", async () => {
    const api = {
      restoreSession: async () => false,
      login: async () => undefined,
      listConversations: async () => [{ id: "chat", title: "报销制度" }],
      isAuthenticated: () => true,
    } as unknown as ApiClient;
    render(<KnowledgeApp api={api} mode="desktop" />);
    fireEvent.change(await screen.findByLabelText("企业标识"), { target: { value: "demo" } });
    fireEvent.change(screen.getByLabelText("用户名"), { target: { value: "admin1" } });
    fireEvent.change(screen.getByLabelText("密码"), { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));
    const more = await screen.findByRole("button", { name: "报销制度的更多操作" });
    fireEvent.keyDown(more, { key: "Enter" });
    const rename = await screen.findByRole("menuitem", { name: "重命名" });
    await waitFor(() => expect(document.activeElement).toBe(rename));
    fireEvent.keyDown(rename, { key: "Escape" });
    await waitFor(() => expect(document.activeElement).toBe(more));
    expect(screen.queryByRole("menuitem", { name: "重命名" })).toBeNull();
    fireEvent.keyDown(more, { key: "ArrowDown" });
    await screen.findByRole("menuitem", { name: "重命名" });
    fireEvent.pointerDown(screen.getByRole("heading", { name: "开始新对话", hidden: true }));
    await waitFor(() => expect(screen.queryByRole("menuitem", { name: "重命名" })).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "收起侧边栏" }));
    expect(screen.getByRole("button", { name: "展开侧边栏" })).toBeTruthy();
  });

  it("copies an answer and shows the selected feedback", async () => {
    const copied: string[] = [];
    const ratings: boolean[] = [];
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: async (text: string) => { copied.push(text); } } });
    const api = {
      restoreSession: async () => false,
      login: async () => undefined,
      listConversations: async () => [],
      createConversation: async () => ({ id: "chat", title: "新会话" }),
      ask: async () => ({ run_id: "run", status: "answered", answer: "报销上限 500 元。", citations: [] }),
      feedback: async (_runId: string, useful: boolean) => { ratings.push(useful); return { id: "rating" }; },
      isAuthenticated: () => true,
    } as unknown as ApiClient;
    render(<KnowledgeApp api={api} mode="desktop" />);
    fireEvent.change(await screen.findByLabelText("企业标识"), { target: { value: "demo" } });
    fireEvent.change(screen.getByLabelText("用户名"), { target: { value: "admin1" } });
    fireEvent.change(screen.getByLabelText("密码"), { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));
    fireEvent.change(await screen.findByRole("textbox", { name: "问题" }), { target: { value: "报销上限？" } });
    fireEvent.click(screen.getByRole("button", { name: "发送问题" }));
    fireEvent.click(await screen.findByRole("button", { name: "复制回答" }));
    await waitFor(() => expect(copied).toEqual(["报销上限 500 元。"]));
    expect(screen.getByRole("button", { name: "已复制回答" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "有帮助" }));
    await waitFor(() => expect(ratings).toEqual([true]));
    expect(screen.getByRole("button", { name: "有帮助" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("renames a history item and confirms deletion before removing it", async () => {
    let items = [{ id: "chat", title: "旧标题" }];
    let deleteAttempts = 0;
    const calls: string[] = [];
    const api = {
      restoreSession: async () => false,
      login: async () => undefined,
      listConversations: async () => items,
      listMessages: async () => [],
      renameConversation: async (id: string, title: string) => {
        calls.push(`rename:${id}:${title}`);
        items = [{ id, title }];
        return items[0];
      },
      deleteConversation: async (id: string) => {
        calls.push(`delete:${id}`);
        if (++deleteAttempts === 1) throw new Error("暂时无法删除对话");
        items = [];
      },
      isAuthenticated: () => true,
    } as unknown as ApiClient;
    render(<KnowledgeApp api={api} mode="desktop" />);
    fireEvent.change(await screen.findByLabelText("企业标识"), { target: { value: "acme" } });
    fireEvent.change(screen.getByLabelText("用户名"), { target: { value: "alice" } });
    fireEvent.change(screen.getByLabelText("密码"), { target: { value: "secret" } });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));
    fireEvent.click(await screen.findByRole("button", { name: "旧标题" }));
    fireEvent.keyDown(screen.getByRole("button", { name: "旧标题的更多操作" }), { key: "Enter" });
    fireEvent.click(await screen.findByRole("menuitem", { name: "重命名" }));
    fireEvent.change(screen.getByLabelText("会话名称"), { target: { value: "  新标题  " } });
    fireEvent.click(screen.getByRole("button", { name: "保存名称" }));
    await screen.findByRole("button", { name: "新标题" });
    expect(calls).toContain("rename:chat:新标题");
    fireEvent.keyDown(screen.getByRole("button", { name: "新标题的更多操作" }), { key: "Enter" });
    fireEvent.click(await screen.findByRole("menuitem", { name: "删除对话" }));
    expect(await screen.findByRole("alertdialog", { name: "删除对话" })).toBeTruthy();
    expect(calls).not.toContain("delete:chat");
    fireEvent.click(screen.getByRole("button", { name: "确认删除" }));
    expect((await screen.findByRole("alert")).textContent).toBe("暂时无法删除对话");
    expect(screen.getByRole("alertdialog", { name: "删除对话" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "确认删除" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(screen.queryByRole("button", { name: "新标题" })).toBeNull();
    expect(calls).toContain("delete:chat");
    expect(screen.getByRole("heading", { name: "开始新对话" })).toBeTruthy();
  });
});
