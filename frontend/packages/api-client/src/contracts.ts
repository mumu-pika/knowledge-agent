// Generated from backend/app/api/contracts.py. Do not edit by hand.

export type CitationSummary = {
  chunk_id: string;
  document_id: string;
  version_id: string;
  title: string;
};

export type AnswerResponse = {
  run_id: string;
  status: "answered" | "insufficient_evidence" | "clarification_needed";
  answer: string;
  citations: CitationSummary[];
};

export type ConversationResponse = {
  id: string;
  title: string;
};

export type MessageResponse = {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: string[];
  sources: CitationSummary[];
};

export type SourceResponse = {
  chunk_id: string;
  document_id: string;
  version_id: string;
  title: string;
  content: string;
  ordinal: number;
};

export type FeedbackResponse = {
  id: string;
};
