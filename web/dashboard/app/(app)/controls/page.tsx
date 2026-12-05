import Link from "next/link";
import { redirect } from "next/navigation";

import { setFlagAction } from "@/app/actions";
import { ControlsScreen } from "@/components/controls";
import { ApiError } from "@/lib/api";
import { loadFlags } from "@/lib/flags";
import { currentSession, getSessionToken } from "@/lib/session";

export const metadata = {
  title: "Kill switches · TravelOS",
};

export default async function ControlsPage({
  searchParams,
}: {
  searchParams: Promise<{ saved?: string }>;
}) {
  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }
  const { saved } = await searchParams;

  let flags;
  try {
    flags = await loadFlags(token);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      redirect("/login");
    }
    const denied = error instanceof ApiError && error.status === 403;
    return (
      <div className="stack stack-lg">
        <header className="page-header">
          <p className="eyebrow">Operations</p>
          <h1>{denied ? "Controls unavailable" : "Kill switches unavailable"}</h1>
        </header>
        <section aria-labelledby="controls-error" className="card">
          <h2 id="controls-error">Nothing is shown</h2>
          <p>
            {denied
              ? "Your role cannot view the kill switches. No switches are displayed."
              : "The switches could not be loaded, so none are displayed. This is not an empty list."}
          </p>
          <Link className="button" href="/controls">
            Try again
          </Link>
        </section>
      </div>
    );
  }

  const session = await currentSession();
  // FLAGS_WRITE is owner-only and cannot be configured away.
  const canEdit = session.kind === "ok" && session.user.role === "owner";

  return (
    <div className="stack stack-lg">
      {saved ? (
        <p className="form-hint" role="status">
          Switch {saved} updated.
        </p>
      ) : null}
      <ControlsScreen action={setFlagAction} canEdit={canEdit} flags={flags} />
    </div>
  );
}
