import Link from "next/link";

import { DraftEditor } from "@/components/draft-editor";
import type { DraftItem, InboxData } from "@/lib/inbox";
import type { BoundSaveAction } from "@/lib/save";

function DraftCard({
  draft,
  action,
}: {
  draft: DraftItem;
  action: BoundSaveAction;
}) {
  return (
    <li className="card inbox-draft">
      <header className="section-header">
        <h3>
          {draft.kind} · {draft.channel}
        </h3>
        <span className="tag">{draft.status}</span>
      </header>
      <p className="review-fineprint">
        Inquiry {draft.inquiry} · {draft.created}
        {draft.codes.length > 0 ? ` · questions: ${draft.codes.join(", ")}` : ""}
      </p>
      {draft.editable ? (
        <DraftEditor action={action} body={draft.body} id={draft.id} />
      ) : (
        <>
          <p className="inbox-body">{draft.body}</p>
          <p className="review-fineprint">
            {draft.approval
              ? "This draft has an approval attached, so its wording cannot change here."
              : `Only drafts in 'draft' status can be edited; this one is '${draft.status}'.`}
          </p>
        </>
      )}
    </li>
  );
}

export function InboxScreen({
  inbox,
  saveAction,
}: {
  inbox: InboxData;
  saveAction: BoundSaveAction;
}) {
  return (
    <div className="stack stack-lg">
      <header className="page-header">
        <p className="eyebrow">Conversations</p>
        <h1>Inbox</h1>
        <p className="lede">Recent threads and the customer-facing drafts waiting on a person.</p>
      </header>

      <div className="inbox-grid">
        <nav aria-label="Conversations" className="card inbox-threads">
          <h2>Threads</h2>
          {inbox.threads.length === 0 ? (
            <p>No messages were recorded.</p>
          ) : (
            <ul className="inbox-list">
              {inbox.threads.map((thread) => (
                <li key={thread.id}>
                  <Link
                    aria-current={thread.id === inbox.selected ? "page" : undefined}
                    href={`/inbox?conversation=${encodeURIComponent(thread.id)}`}
                  >
                    <span className="inbox-thread-top">
                      <span className="tag">{thread.channel}</span>
                      <span className="review-fineprint">
                        {thread.short} · {thread.when}
                      </span>
                    </span>
                    <span className="inbox-preview">{thread.preview}</span>
                    <span className="review-fineprint">
                      {thread.count} message{thread.count === 1 ? "" : "s"} · last {thread.direction}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </nav>

        <section aria-labelledby="thread-heading" className="card inbox-thread">
          <h2 id="thread-heading">
            {inbox.selected ? `Thread ${inbox.selected.slice(0, 8)}` : "Thread"}
          </h2>
          {!inbox.selected ? (
            <p>Select a thread to read its messages.</p>
          ) : inbox.messages.length === 0 ? (
            <p>No messages were recorded in this thread.</p>
          ) : (
            <ol className="inbox-messages">
              {inbox.messages.map((message) => (
                <li key={message.id} className={`inbox-message inbox-${message.direction}`}>
                  <p className="review-fineprint">
                    {message.direction} · {message.channel} · {message.when}
                  </p>
                  <p className="inbox-body">{message.body}</p>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>

      <section aria-labelledby="drafts-heading" className="stack">
        <h2 id="drafts-heading">Drafts</h2>
        {inbox.drafts.length === 0 ? (
          <p className="card">No drafts are stored.</p>
        ) : (
          <ul className="inbox-drafts">
            {inbox.drafts.map((draft) => (
              <DraftCard action={saveAction} draft={draft} key={draft.id} />
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
