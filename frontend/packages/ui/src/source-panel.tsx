import React, { useId } from "react";
import { X } from "lucide-react";
import type { Source } from "@knowledge-agent/api-client";
import { Button } from "./components/button";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "./components/sheet";

export type SourceState =
  | { kind: "loading" | "unavailable" | "failed"; title: string }
  | { kind: "ready"; source: Source };

export function SourcePanel({ state, narrow, onClose, restoreFocus }: {
  state: SourceState;
  narrow: boolean;
  onClose: () => void;
  restoreFocus: () => void;
}) {
  const titleId = useId();
  const title = state.kind === "ready" ? state.source.title : state.title;
  const close = <Button variant="ghost" size="icon" aria-label="关闭来源" onClick={onClose}><X aria-hidden="true" /></Button>;
  const body = state.kind === "ready"
    ? <><small>段落 {state.source.ordinal + 1}</small><p>{state.source.content}</p></>
    : <p role={state.kind === "loading" ? "status" : "alert"}>{
      state.kind === "loading" ? "正在加载引用来源…"
        : state.kind === "unavailable" ? "该引用已不可访问。"
          : "暂时无法读取该引用，请稍后重试。"
    }</p>;

  if (narrow) {
    return <Sheet open onOpenChange={(open) => { if (!open) onClose(); }}>
      <SheetContent
        className="ka-source ka-source-sheet"
        showCloseButton={false}
        onCloseAutoFocus={(event) => { event.preventDefault(); restoreFocus(); }}
      >
        <div className="ka-source-header"><SheetTitle>{title}</SheetTitle>{close}</div>
        <SheetDescription className="sr-only">引用来源</SheetDescription>
        {body}
      </SheetContent>
    </Sheet>;
  }

  return <aside className="ka-source" aria-labelledby={titleId}>
    <div className="ka-source-header"><h2 id={titleId}>{title}</h2>{close}</div>
    {body}
  </aside>;
}
