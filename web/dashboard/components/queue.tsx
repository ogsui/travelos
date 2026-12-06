import Link from "next/link";

import type { ApprovalItem, TaskItem } from "@/lib/queue";

const KNOWN_PRIORITIES = new Set(["low", "normal", "high", "urgent"]);

function priorityClass(priority: string): string {
  return KNOWN_PRIORITIES.has(priority) ? `pill-${priority}` : "pill-normal";
}

export function ApprovalQueue({ items }: { items: ApprovalItem[] }) {
  return (
    <section aria-labelledby="approvals-heading" className="card queue-section">
      <header className="section-header">
        <h2 id="approvals-heading">Approvals waiting</h2>
        <span className="count">{items.length}</span>
      </header>

      {items.length === 0 ? (
        <p className="queue-empty">Nothing is waiting for approval.</p>
      ) : (
        <ul className="queue-list">
          {items.map((item) => (
            <li className="queue-item" key={item.id}>
              <div className="queue-item-head">
                <code className="tag">{item.actionType}</code>
                <span className="pill">Level {item.level}</span>
                {item.requiresFourEyes ? (
                  <span className="pill pill-high">Two-person</span>
                ) : null}
              </div>
              <p className="queue-subject">{item.subject}</p>
              <p className="queue-meta">{item.requested}</p>
              <Link
                aria-label={`Review approval ${item.id}`}
                className="queue-link"
                href={`/approvals/${item.id}`}
              >
                Review
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function HumanTaskQueue({
  items,
  denied,
}: {
  items: TaskItem[];
  denied: boolean;
}) {
  return (
    <section aria-labelledby="tasks-heading" className="card queue-section">
      <header className="section-header">
        <h2 id="tasks-heading">Open tasks</h2>
        {denied ? null : <span className="count">{items.length}</span>}
      </header>

      {denied ? (
        <p className="queue-empty">Your role cannot see the task queue.</p>
      ) : items.length === 0 ? (
        <p className="queue-empty">No open tasks.</p>
      ) : (
        <ul className="queue-list">
          {items.map((item) => (
            <li className="queue-item" key={item.id}>
              <div className="queue-item-head">
                <code className="tag">{item.taskType}</code>
                <span className={`pill ${priorityClass(item.priority)}`}>{item.priority}</span>
              </div>
              <p className="queue-title">{item.title}</p>
              <p className="queue-meta">
                {item.assignee} · {item.due}
              </p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
