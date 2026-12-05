/** Server-side loaders and pure view models for the staff inbox. */

import { apiRequest } from "@/lib/api";
import { formatWhen } from "@/lib/review";

export type ApiMessage = {
  id: string;
  conversation_id: string;
  customer_id: string | null;
  contact_id: string | null;
  channel: string;
  direction: "inbound" | "outbound";
  body: string;
  media_refs: string[];
  template_id: string | null;
  status: string;
  occurred_at: string;
};

export type ApiDraft = {
  id: string;
  inquiry_id: string;
  conversation_id: string | null;
  contact_id: string | null;
  approval_id: string | null;
  channel: string;
  kind: string;
  body: string;
  question_codes: string[];
  status: string;
  created_at: string;
  sent_at: string | null;
  editable: boolean;
};

export type ThreadItem = {
  id: string;
  short: string;
  channel: string;
  when: string;
  preview: string;
  direction: "inbound" | "outbound";
  count: number;
};

export type MessageItem = {
  id: string;
  channel: string;
  direction: "inbound" | "outbound";
  when: string;
  body: string;
};

export type DraftItem = {
  id: string;
  inquiry: string;
  channel: string;
  kind: string;
  status: string;
  body: string;
  codes: string[];
  editable: boolean;
  approval: boolean;
  created: string;
};

export type InboxData = {
  threads: ThreadItem[];
  messages: MessageItem[];
  selected: string | null;
  drafts: DraftItem[];
};

export function shortId(id: string): string {
  return id.slice(0, 8);
}

export function preview(body: string, max = 120): string {
  const clean = body.replace(/\s+/g, " ").trim();
  return clean.length > max ? `${clean.slice(0, max)}…` : clean;
}

/** The API returns messages newest first; keep that order for the thread list. */
export function groupThreads(messages: ApiMessage[]): ThreadItem[] {
  const threads = new Map<string, ThreadItem>();
  for (const message of messages) {
    const existing = threads.get(message.conversation_id);
    if (existing) {
      existing.count += 1;
      continue;
    }
    threads.set(message.conversation_id, {
      id: message.conversation_id,
      short: shortId(message.conversation_id),
      channel: message.channel,
      when: formatWhen(message.occurred_at),
      preview: preview(message.body),
      direction: message.direction,
      count: 1,
    });
  }
  return [...threads.values()];
}

export function toDraft(row: ApiDraft): DraftItem {
  return {
    id: row.id,
    inquiry: shortId(row.inquiry_id),
    channel: row.channel,
    kind: row.kind,
    status: row.status,
    body: row.body,
    codes: row.question_codes,
    editable: row.editable,
    approval: row.approval_id !== null,
    created: formatWhen(row.created_at),
  };
}

/** Loads the thread list, drafts and (optionally) one thread in parallel. */
export async function loadInbox(
  token: string,
  conversationId?: string,
): Promise<InboxData> {
  const [timeline, drafts, detail] = await Promise.all([
    apiRequest<ApiMessage[]>("/crm/timeline?limit=100", { token }),
    apiRequest<ApiDraft[]>("/drafts?limit=50", { token }),
    conversationId
      ? apiRequest<ApiMessage[]>(
          `/crm/timeline?conversation_id=${encodeURIComponent(conversationId)}&limit=50`,
          { token },
        )
      : Promise.resolve(null),
  ]);

  return {
    threads: groupThreads(timeline),
    messages: (detail ?? []).map((message) => ({
      id: message.id,
      channel: message.channel,
      direction: message.direction,
      when: formatWhen(message.occurred_at),
      body: message.body,
    })).reverse(),
    selected: conversationId ?? null,
    drafts: drafts.map(toDraft),
  };
}

export async function updateDraft(token: string, id: string, body: string): Promise<void> {
  await apiRequest<void>(`/drafts/${encodeURIComponent(id)}`, {
    method: "PATCH",
    token,
    body: { body },
  });
}
