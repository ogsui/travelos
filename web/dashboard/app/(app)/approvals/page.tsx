import Link from "next/link";
import { redirect } from "next/navigation";

import { ApprovalQueue, HumanTaskQueue } from "@/components/queue";
import { ApiError } from "@/lib/api";
import { loadQueue, type QueueData } from "@/lib/queue";
import { getSessionToken } from "@/lib/session";

export const metadata = {
  title: "Approvals · TravelOS",
};

export default async function ApprovalsPage({
  searchParams,
}: {
  searchParams: Promise<{ decided?: string }>;
}) {
  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }
  const { decided } = await searchParams;
  const banner =
    decided === "approve"
      ? "Approval recorded."
      : decided === "reject"
        ? "Rejection recorded."
        : null;

  let queue: QueueData;
  try {
    queue = await loadQueue(token);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      redirect("/login");
    }
    return (
      <div className="stack stack-lg">
        <header className="page-header">
          <p className="eyebrow">Queue</p>
          <h1>Approvals</h1>
        </header>
        <section aria-labelledby="queue-error" className="card">
          <h2 id="queue-error">Queue unavailable</h2>
          <p>
            The queue could not be loaded, so nothing is shown. This is not an empty queue: the
            API could not be reached or refused the request.
          </p>
          <Link className="button" href="/approvals">
            Try again
          </Link>
        </section>
      </div>
    );
  }

  return (
    <div className="stack stack-lg">
      <header className="page-header">
        <p className="eyebrow">Queue</p>
        <h1>Approvals</h1>
        <p className="lede">Everything waiting on a person, most urgent first.</p>
      </header>

      {banner ? (
        <p className="form-hint" role="status">
          {banner}
        </p>
      ) : null}

      <ApprovalQueue items={queue.approvals} />
      <HumanTaskQueue denied={queue.tasksDenied} items={queue.tasks} />
    </div>
  );
}
