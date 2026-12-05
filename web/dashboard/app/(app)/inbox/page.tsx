import Link from "next/link";
import { redirect } from "next/navigation";

import { saveDraftAction } from "@/app/actions";
import { InboxScreen } from "@/components/inbox";
import { ApiError } from "@/lib/api";
import { loadInbox } from "@/lib/inbox";
import { getSessionToken } from "@/lib/session";

export const metadata = {
  title: "Inbox · TravelOS",
};

export default async function InboxPage({
  searchParams,
}: {
  searchParams: Promise<{ conversation?: string; saved?: string }>;
}) {
  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }
  const { conversation, saved } = await searchParams;

  let inbox;
  try {
    inbox = await loadInbox(token, conversation);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      redirect("/login");
    }
    return (
      <div className="stack stack-lg">
        <header className="page-header">
          <p className="eyebrow">Conversations</p>
          <h1>Inbox unavailable</h1>
        </header>
        <section aria-labelledby="inbox-error" className="card">
          <h2 id="inbox-error">Nothing is shown</h2>
          <p>
            The inbox could not be loaded, so no threads or drafts are displayed. This is not an
            empty inbox: the API could not be reached or refused the request.
          </p>
          <Link className="button" href="/inbox">
            Try again
          </Link>
        </section>
      </div>
    );
  }

  return (
    <div className="stack stack-lg">
      {saved ? (
        <p className="form-hint" role="status">
          Draft saved.
        </p>
      ) : null}
      <InboxScreen inbox={inbox} saveAction={saveDraftAction} />
    </div>
  );
}
