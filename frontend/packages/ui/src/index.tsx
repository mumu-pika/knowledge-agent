import React, { useEffect, useId, useLayoutEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { ArrowUp, Check, Copy, Ellipsis, Eye, EyeOff, FileText, LoaderCircle, Moon, PanelLeftClose, PanelLeftOpen, Plus, Sun, ThumbsDown, ThumbsUp, X } from "lucide-react";
import { QuestionRequestError } from "@knowledge-agent/api-client";
import type { Answer, ApiClient, Citation, ClientMode, Conversation, Message } from "@knowledge-agent/api-client";
import { Alert } from "./components/alert";
import { AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogTitle } from "./components/alert-dialog";
import { Button } from "./components/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "./components/dropdown-menu";
import { Input } from "./components/input";
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput } from "./components/input-group";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "./components/tooltip";
import { SourcePanel, type SourceState } from "./source-panel";

type DisplayMessage = { id?: string; role: "user" | "assistant"; content: string; citations: Citation[]; runId?: string; status?: Answer["status"] };

type DemoCredentials = { tenant: string; username: string; password: string };
const invalidCredentialsMessage = "企业标识、用户名或密码有误，请检查后重试。";
const themeStorageKey = "knowledge-agent-theme";

export function KnowledgeApp({ api, mode, demoCredentials }: { api: ApiClient; mode: ClientMode; demoCredentials?: DemoCredentials }) {
  const [ready, setReady] = useState(false);
  const [loggedIn, setLoggedIn] = useState(false);
  const [tenant, setTenant] = useState(demoCredentials?.tenant ?? "");
  const [username, setUsername] = useState(demoCredentials?.username ?? "");
  const [password, setPassword] = useState(demoCredentials?.password ?? "");
  const [passwordVisible, setPasswordVisible] = useState(false);
  const passwordId = useId();
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [hasMoreConversations, setHasMoreConversations] = useState(false);
  const [hasOlderMessages, setHasOlderMessages] = useState(false);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<DisplayMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [source, setSource] = useState<SourceState | null>(null);
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [error, setError] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<Conversation | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [narrowSource, setNarrowSource] = useState(false);
  const [dark, setDark] = useState(false);
  const [copiedIndex, setCopiedIndex] = useState<number | null>(null);
  const [feedback, setFeedback] = useState<Record<string, boolean>>({});
  const [feedbackPending, setFeedbackPending] = useState<string | null>(null);
  const questionInput = useRef<HTMLTextAreaElement>(null);
  const messageList = useRef<HTMLElement>(null);
  const prependScroll = useRef<{ height: number; top: number } | null>(null);
  const pendingRequest = useRef<{ question: string; id: string; conversationId: string | null } | null>(null);
  const sending = useRef(false);
  const selectionRequest = useRef(0);
  const sourceRequest = useRef(0);
  const sourceTrigger = useRef<HTMLButtonElement>(null);
  const navigationAction = useRef<HTMLButtonElement>(null);
  const newConversation = useRef<HTMLButtonElement>(null);
  const movingMenuFocus = useRef(false);

  function closeSource(restoreFocus = false) {
    sourceRequest.current++;
    setSource(null);
    if (restoreFocus && !narrowSource) sourceTrigger.current?.focus();
  }

  function clearWorkspace() {
    setLoggedIn(false); setConversations([]); setActiveId(null); setMessages([]);
    setQuestion(""); setEditingId(null); setDeleteTarget(null); closeSource();
    setHasMoreConversations(false); setHasOlderMessages(false); setLoadingMessages(false);
    setCopiedIndex(null); setFeedback({}); setFeedbackPending(null);
    pendingRequest.current = null;
    selectionRequest.current++;
  }

  function showError(caught: unknown) {
    if (!api.isAuthenticated()) {
      clearWorkspace();
      setError("会话已过期，请重新登录。");
    } else setError(messageOf(caught));
  }

  useEffect(() => {
    let live = true;
    api.restoreSession().then(async (ok) => {
      if (!live) return;
      setLoggedIn(ok);
      if (ok) { const rows = await api.listConversations(); setConversations(rows); setHasMoreConversations(rows.length === 50); }
    }).catch(() => setError("会话恢复失败，请重新登录。"))
      .finally(() => { if (live) setReady(true); });
    return () => { live = false; };
  }, [api]);

  useEffect(() => {
    if (window.matchMedia?.("(max-width: 650px)").matches) setSidebarOpen(false);
    const breakpoint = window.matchMedia?.("(max-width: 950px)");
    if (!breakpoint) return;
    const update = () => setNarrowSource(breakpoint.matches);
    update();
    breakpoint.addEventListener("change", update);
    return () => breakpoint.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    let savedDark = false;
    try { savedDark = window.localStorage.getItem(themeStorageKey) === "dark"; } catch { /* Storage can be disabled. */ }
    setDark(savedDark);
    document.documentElement.dataset.theme = savedDark ? "dark" : "light";
    return () => { delete document.documentElement.dataset.theme; };
  }, []);

  function toggleTheme() {
    const theme = dark ? "light" : "dark";
    setDark(!dark);
    document.documentElement.dataset.theme = theme;
    try { window.localStorage.setItem(themeStorageKey, theme); } catch { /* The current theme still applies. */ }
  }

  useLayoutEffect(() => {
    const list = messageList.current;
    if (!list) return;
    if (prependScroll.current) {
      list.scrollTop = prependScroll.current.top + list.scrollHeight - prependScroll.current.height;
      prependScroll.current = null;
    } else list.scrollTop = list.scrollHeight;
  }, [messages, busy]);

  useEffect(() => {
    const input = questionInput.current;
    if (!input) return;
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 180)}px`;
  }, [question]);

  function onQuestionKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  async function copyAnswer(content: string, index: number) {
    try {
      await navigator.clipboard.writeText(content);
      setCopiedIndex(index);
    } catch { setError("复制失败，请检查剪贴板权限。"); }
  }

  async function rateAnswer(runId: string, useful: boolean) {
    setFeedbackPending(runId);
    try {
      await api.feedback(runId, useful);
      setFeedback((current) => ({ ...current, [runId]: useful }));
    } catch (caught) { setError(messageOf(caught)); }
    finally { setFeedbackPending(null); }
  }

  async function login(event: FormEvent) {
    event.preventDefault();
    setPasswordVisible(false);
    setBusy(true); setError("");
    try {
      await api.login(tenant.trim(), username.trim(), password);
      setPassword("");
      const rows = await api.listConversations();
      setConversations(rows); setHasMoreConversations(rows.length === 50);
      setLoggedIn(true);
    } catch (caught) { setError(loginMessageOf(caught)); }
    finally { setBusy(false); }
  }

  async function selectConversation(id: string) {
    if (sending.current) return;
    const request = ++selectionRequest.current;
    setActiveId(id); closeSource(); setError(""); setCopiedIndex(null);
    if (pendingRequest.current && pendingRequest.current.conversationId !== id) {
      pendingRequest.current = null;
      setQuestion("");
    }
    setLoadingMessages(true);
    setMessages([]); setHasOlderMessages(false);
    if (window.matchMedia?.("(max-width: 650px)").matches) setSidebarOpen(false);
    try {
      const rows = await api.listMessages(id);
      if (request !== selectionRequest.current) return;
      const display = rows.map((row: Message) => ({ id: row.id, role: row.role,
        content: row.content, citations: row.sources ?? [] }));
      if (!api.isAuthenticated()) throw new Error("session expired");
      setMessages(display); setHasOlderMessages(rows.length === 50);
    } catch (caught) {
      if (request === selectionRequest.current) showError(caught);
    } finally {
      if (request === selectionRequest.current) setLoadingMessages(false);
    }
  }

  async function loadMoreConversations() {
    const before = conversations.at(-1)?.id;
    if (!before) return;
    try {
      const rows = await api.listConversations(before);
      setConversations((current) => [...current, ...rows]);
      setHasMoreConversations(rows.length === 50);
    } catch (caught) { showError(caught); }
  }

  async function loadOlderMessages() {
    const before = messages[0]?.id;
    if (!activeId || !before) return;
    const request = selectionRequest.current;
    const list = messageList.current;
    try {
      const rows = await api.listMessages(activeId, before);
      if (request !== selectionRequest.current) return;
      prependScroll.current = list ? { height: list.scrollHeight, top: list.scrollTop } : null;
      setMessages((current) => [...rows.map((row) => ({ id: row.id, role: row.role,
        content: row.content, citations: row.sources ?? [] })), ...current]);
      setHasOlderMessages(rows.length === 50);
    } catch (caught) { if (request === selectionRequest.current) showError(caught); }
  }

  async function send(event: FormEvent) {
    event.preventDefault();
    const value = question.trim();
    if (!value || busy || sending.current || loadingMessages) return;
    const pending = pendingRequest.current;
    const requestId = pending?.question === value && pending.conversationId === activeId
      ? pending.id
      : (globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`);
    const request = { question: value, id: requestId, conversationId: activeId };
    pendingRequest.current = request;
    sending.current = true;
    setAsking(true);
    setBusy(true); setError(""); setQuestion(""); setCopiedIndex(null);
    let appended = false;
    try {
      let id = activeId;
      if (!id) {
        const conversation = await api.createConversation(value.slice(0, 40));
        if (pendingRequest.current !== request) return;
        id = conversation.id;
        request.conversationId = id;
        setConversations((current) => [conversation, ...current]);
        setActiveId(id);
      }
      setMessages((current) => [...current, { role: "user", content: value, citations: [] }]);
      appended = true;
      const answer: Answer = await api.ask(id, value, requestId);
      if (pendingRequest.current !== request) return;
      pendingRequest.current = null;
      setMessages((current) => [...current, {
        role: "assistant", content: answer.answer, citations: answer.citations, runId: answer.run_id, status: answer.status,
      }]);
    } catch (caught) {
      if (pendingRequest.current !== request) return;
      if (caught instanceof QuestionRequestError && caught.code && caught.code !== "request_in_progress") {
        pendingRequest.current = null;
      }
      const authenticated = api.isAuthenticated();
      showError(new Error(questionMessageOf(caught)));
      if (authenticated) setQuestion(value);
      if (appended) setMessages((current) => current.at(-1)?.role === "user" && current.at(-1)?.content === value
        ? current.slice(0, -1) : current);
    }
    finally { sending.current = false; setAsking(false); setBusy(false); questionInput.current?.focus(); }
  }

  async function openSource(citation: Citation, trigger: HTMLButtonElement) {
    const request = ++sourceRequest.current;
    sourceTrigger.current = trigger;
    setSource({ kind: "loading", title: citation.title });
    try {
      const document = await api.source(citation.chunk_id);
      if (request === sourceRequest.current) setSource({ kind: "ready", source: document });
    } catch (caught) {
      if (request !== sourceRequest.current) return;
      if (!api.isAuthenticated()) { showError(caught); return; }
      const unavailable = /^Request failed \((403|404|410)\)$/.test(messageOf(caught));
      setSource({ kind: unavailable ? "unavailable" : "failed", title: citation.title });
    }
  }

  async function renameConversation(event: FormEvent) {
    event.preventDefault();
    const title = editTitle.trim();
    if (!editingId) return;
    if (!title) { setError("会话名称不能为空。"); return; }
    setBusy(true); setError("");
    try {
      const updated = await api.renameConversation(editingId, title);
      setConversations((current) => current.map((item) => item.id === updated.id ? updated : item));
      setEditingId(null);
    } catch (caught) { showError(caught); }
    finally { setBusy(false); }
  }

  async function deleteConversation() {
    if (!deleteTarget) return;
    setBusy(true); setError("");
    try {
      await api.deleteConversation(deleteTarget.id);
      setConversations((current) => current.filter((item) => item.id !== deleteTarget.id));
      if (activeId === deleteTarget.id) {
        selectionRequest.current++; setLoadingMessages(false);
        setActiveId(null); setMessages([]); closeSource(); pendingRequest.current = null;
        setHasOlderMessages(false); setQuestion("");
      }
      setDeleteTarget(null);
    } catch (caught) { showError(caught); }
    finally { setBusy(false); }
  }

  async function logout() {
    await api.logout();
    clearWorkspace();
    setError("");
  }

  const themeLabel = dark ? "切换浅色主题" : "切换深色主题";
  const themeButton = <TooltipProvider>
    <Tooltip>
      <TooltipTrigger asChild>
        <Button variant="ghost" size="icon" type="button" aria-label={themeLabel} onClick={toggleTheme}>
          {dark ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
        </Button>
      </TooltipTrigger>
      <TooltipContent>{themeLabel}</TooltipContent>
    </Tooltip>
  </TooltipProvider>;

  if (!ready) return <main className="ka-loading" role="status">正在加载知识助手…</main>;
  const invalidLogin = error === invalidCredentialsMessage;
  if (!loggedIn) return <main className="ka-login-shell">
    {error && !invalidLogin && <Alert variant="destructive" className="ka-login-alert">{error}</Alert>}
    <form className="ka-login" onSubmit={login}>
      <div className="ka-login-header"><div className="ka-brand">K<span>A</span></div>{themeButton}</div>
      <h1>Knowledge Agent</h1>
      <p>企业知识问答工作台</p>
      <label className="ka-field">企业标识<Input required value={tenant} onChange={(event) => setTenant(event.target.value)} autoComplete="organization" /></label>
      <label className="ka-field">用户名<Input required value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" /></label>
      <div className="ka-field">
        <label htmlFor={passwordId}>密码</label>
        <InputGroup className="ka-password-control">
          <InputGroupInput
            id={passwordId}
            required
            type={passwordVisible ? "text" : "password"}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            autoComplete="current-password"
          />
          <InputGroupAddon align="inline-end">
            <InputGroupButton
              size="icon-sm"
              aria-label={passwordVisible ? "隐藏密码" : "显示密码"}
              aria-controls={passwordId}
              disabled={busy}
              onClick={() => setPasswordVisible((visible) => !visible)}
            >
              {passwordVisible ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
            </InputGroupButton>
          </InputGroupAddon>
        </InputGroup>
      </div>
      {invalidLogin && <Alert variant="destructive" className="ka-login-inline-error">{error}</Alert>}
      <Button className="ka-login-submit" disabled={busy} type="submit">{busy ? "正在登录…" : "登录"}</Button>
      <small>{mode === "desktop" ? "桌面客户端" : "网页端"} · 私有知识服务</small>
    </form>
  </main>;

  return <div className={`ka-shell ${sidebarOpen ? "" : "ka-sidebar-collapsed"}`}>
    <aside className="ka-sidebar">
      <div className="ka-sidebar-brand"><div className="ka-brand">K<span>A</span></div><strong>Knowledge Agent</strong><button className="ka-sidebar-toggle" type="button" aria-label="收起侧边栏" title="收起侧边栏" onClick={() => setSidebarOpen(false)}><PanelLeftClose aria-hidden="true" size={18} /></button></div>
      <button ref={newConversation} className="ka-new" disabled={busy} onClick={() => {
        selectionRequest.current++; setLoadingMessages(false);
        setActiveId(null); setMessages([]); closeSource(); setEditingId(null); setCopiedIndex(null);
        setQuestion(""); setError(""); setHasOlderMessages(false);
        pendingRequest.current = null;
        if (window.matchMedia?.("(max-width: 650px)").matches) setSidebarOpen(false);
        questionInput.current?.focus();
      }}><Plus aria-hidden="true" size={16} /> 新建对话</button>
      <div className="ka-sidebar-label">历史对话</div>
      <nav aria-label="历史对话">
        {conversations.map((item) => <div className={`ka-conversation-row ${activeId === item.id ? "ka-selected" : ""}`} key={item.id}>
          {editingId === item.id
            ? <form className="ka-conversation-edit" onSubmit={renameConversation}>
              <input aria-label="会话名称" maxLength={200} value={editTitle} onChange={(e) => setEditTitle(e.target.value)} autoFocus />
              <button type="submit" aria-label="保存名称" disabled={busy}><Check aria-hidden="true" size={15} /></button>
              <button type="button" aria-label="取消重命名" onClick={() => setEditingId(null)}><X aria-hidden="true" size={15} /></button>
            </form>
            : <>
              <button className="ka-conversation-open" aria-current={activeId === item.id ? "true" : undefined} disabled={asking} onClick={() => void selectConversation(item.id)} title={item.title}>{item.title}</button>
              <DropdownMenu modal={false}>
                <DropdownMenuTrigger asChild>
                  <button className="ka-conversation-more" type="button" aria-label={`${item.title}的更多操作`} disabled={busy} onFocus={(event) => { navigationAction.current = event.currentTarget; }} onPointerDown={(event) => { navigationAction.current = event.currentTarget; }}><Ellipsis aria-hidden="true" size={17} /></button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" onCloseAutoFocus={(event) => {
                  if (movingMenuFocus.current) { event.preventDefault(); movingMenuFocus.current = false; }
                }}>
                  <DropdownMenuItem onSelect={() => { movingMenuFocus.current = true; setEditingId(item.id); setEditTitle(item.title); }}>重命名</DropdownMenuItem>
                  <DropdownMenuItem variant="destructive" onSelect={() => { movingMenuFocus.current = true; setError(""); setDeleteTarget(item); }}>删除对话</DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </>}
        </div>)}
      </nav>
      {hasMoreConversations && <button type="button" onClick={() => void loadMoreConversations()}>加载更多对话</button>}
      <div className="ka-sidebar-footer">
        <div className="ka-account"><span className="ka-avatar" aria-hidden="true">{username.slice(0, 1).toUpperCase() || "U"}</span><div><strong>{username}</strong><small>{tenant}</small></div></div>
        <button className="ka-logout" disabled={busy} onClick={() => void logout()}>退出登录</button>
      </div>
    </aside>
    <main className="ka-main">
      <header>
        <div className="ka-header-title">
          {!sidebarOpen && <button className="ka-sidebar-toggle" type="button" aria-label="展开侧边栏" title="展开侧边栏" onClick={() => setSidebarOpen(true)}><PanelLeftOpen aria-hidden="true" size={18} /></button>}
          <h1>{activeId ? conversations.find((item) => item.id === activeId)?.title ?? "对话" : "开始新对话"}</h1>
        </div>
        <div className="ka-header-actions"><span className="ka-status">私有部署</span>{themeButton}</div>
      </header>
      <section className="ka-messages" aria-label="对话内容" aria-busy={asking || loadingMessages} ref={messageList}>
        {hasOlderMessages && <button type="button" onClick={() => void loadOlderMessages()}>加载更早消息</button>}
        {!loadingMessages && messages.length === 0 && <div className="ka-empty"><h2>你想查找什么企业知识？</h2></div>}
        {messages.map((item, index) => <article key={index} className={`ka-message ka-${item.role}`}>
          <div className="ka-message-role">{item.role === "user" ? "你" : "Knowledge Agent"}</div>
          {item.status === "clarification_needed" && <span className="ka-answer-status">需要补充信息</span>}
          {item.status === "insufficient_evidence" && <span className="ka-answer-status">证据不足</span>}
          <p>{item.content}</p>
          {item.citations.length > 0 && <div className="ka-citations" aria-label="引用来源">
            {item.citations.map((citation, citationIndex) => <button type="button" key={citation.chunk_id}
              onClick={(event) => void openSource(citation, event.currentTarget)}>
              <FileText size={14} aria-hidden="true" /> <span>{citationIndex + 1}. {citation.title}</span>
            </button>)}
          </div>}
          {item.role === "assistant" && <div className="ka-message-actions">
            <button type="button" onClick={() => void copyAnswer(item.content, index)}
              aria-label={copiedIndex === index ? "已复制回答" : "复制回答"} title={copiedIndex === index ? "已复制" : "复制回答"}>
              {copiedIndex === index ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}
            </button>
            {item.runId && <div className="ka-feedback" role="group" aria-label="回答反馈">
              <button type="button" aria-label="有帮助" title="有帮助" aria-pressed={feedback[item.runId] === true} disabled={feedbackPending === item.runId} onClick={() => void rateAnswer(item.runId!, true)}><ThumbsUp size={16} aria-hidden="true" /></button>
              <button type="button" aria-label="没帮助" title="没帮助" aria-pressed={feedback[item.runId] === false} disabled={feedbackPending === item.runId} onClick={() => void rateAnswer(item.runId!, false)}><ThumbsDown size={16} aria-hidden="true" /></button>
            </div>}
          </div>}
        </article>)}
      </section>
      {loadingMessages && <p className="ka-thinking" role="status">正在加载对话…</p>}
      {asking && <p className="ka-thinking" role="status"><LoaderCircle size={16} aria-hidden="true" className="motion-safe:animate-spin" /> 正在查找授权资料并生成回答…</p>}
      {error && !deleteTarget && <div className="ka-error" role="alert">{error}</div>}
      <div className="ka-compose-wrap"><form className="ka-compose" onSubmit={send}><textarea ref={questionInput} rows={1} aria-label="问题" placeholder="输入你的问题…" value={question} readOnly={asking} onChange={(e) => setQuestion(e.target.value)} onKeyDown={onQuestionKeyDown} /><button disabled={busy || loadingMessages || !question.trim()} type="submit" aria-label="发送问题" title="发送问题"><ArrowUp aria-hidden="true" size={20} /></button></form><span className="ka-compose-hint">Enter 发送 · Shift+Enter 换行</span></div>
    </main>
    {source && <SourcePanel state={source} narrow={narrowSource} onClose={() => closeSource(true)}
      restoreFocus={() => sourceTrigger.current?.focus()} />}
    <AlertDialog open={deleteTarget !== null} onOpenChange={(open) => { if (!open && !busy) { setDeleteTarget(null); setError(""); } }}>
      {deleteTarget && <AlertDialogContent onCloseAutoFocus={(event) => {
        event.preventDefault();
        const trigger = navigationAction.current;
        (trigger?.isConnected ? trigger : newConversation.current)?.focus();
      }}>
        <AlertDialogTitle>删除对话</AlertDialogTitle>
        <AlertDialogDescription className="[overflow-wrap:anywhere]">确定删除“{deleteTarget.title}”吗？对话消息、运行记录和反馈也会被删除，此操作无法撤销。</AlertDialogDescription>
        {error && <Alert variant="destructive">{error}</Alert>}
        <div className="ka-dialog-actions">
          <AlertDialogCancel disabled={busy} variant="outline">取消</AlertDialogCancel>
          <Button variant="destructive" disabled={busy} onClick={() => void deleteConversation()}>确认删除</Button>
        </div>
      </AlertDialogContent>}
    </AlertDialog>
  </div>;
}

function messageOf(error: unknown): string { return error instanceof Error ? error.message : "操作失败，请稍后再试。"; }

function questionMessageOf(error: unknown): string {
  if (error instanceof QuestionRequestError) {
    if (error.code === "deadline_exceeded") return "问题请求超时，已保留输入，请重试。";
    if (error.code === "request_in_progress") return "上一次请求仍在处理中，请稍后重试。";
    if (error.code === "previous_request_failed") return "上一次问答未完成，可以重新提交。";
  }
  const message = messageOf(error);
  if (/timeout|timed out|Request failed \((408|504)\)/i.test(message)) return "问题请求超时，已保留输入，请重试。";
  if (/fetch|NetworkError|Request failed \(5\d\d\)/i.test(message)) return "问答服务暂时不可用，已保留输入，请稍后重试。";
  return message;
}

function loginMessageOf(error: unknown): string {
  const message = error instanceof Error ? error.message : "";
  if (message === "Request failed (401)") return invalidCredentialsMessage;
  if (/Failed to fetch|fetch failed|NetworkError|Load failed|error sending request|connection refused|ECONNREFUSED/i.test(message)) {
    return "无法连接到服务，请确认后端已启动，然后重试。";
  }
  if (/Request failed \(5\d\d\)/.test(message)) return "登录服务暂时不可用，请稍后重试。";
  return "登录失败，请稍后重试。";
}
