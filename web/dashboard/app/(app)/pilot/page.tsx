import { redirect } from "next/navigation";

import {
  recordPilotChannelStageAction,
  signPilotChecklistAction,
} from "@/app/actions";
import { PilotScreen } from "@/components/pilot";
import { ApiError } from "@/lib/api";
import { currentSession, getSessionToken } from "@/lib/session";
import { loadPilotMonitoring, loadPilotStatus } from "@/lib/pilot";
import type { PilotMonitoring, PilotStatus } from "@/lib/pilot-state";

export const metadata = {
  title: "Pilot readiness - TravelOS",
};

const NOTICES: Record<string, string> = {
  checklist: "Go-live evidence signed.",
  channel: "Channel stage recorded.",
};

export default async function PilotPage({
  searchParams,
}: {
  searchParams: Promise<{ notice?: string }>;
}) {
  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }
  const { notice } = await searchParams;

  let status: PilotStatus;
  let monitoring: PilotMonitoring;
  try {
    [status, monitoring] = await Promise.all([
      loadPilotStatus(token),
      loadPilotMonitoring(token),
    ]);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      redirect("/login");
    }
    const denied = error instanceof ApiError && error.status === 403;
    return (
      <div className="stack stack-lg">
        <header className="page-header">
          <p className="eyebrow">Pilot</p>
          <h1>{denied ? "Pilot unavailable" : "Pilot data unavailable"}</h1>
        </header>
        <section aria-labelledby="pilot-error" className="card">
          <h2 id="pilot-error">Nothing is shown</h2>
          <p>
            {denied
              ? "Your role cannot view pilot readiness or monitoring."
              : "The pilot readiness and monitoring data could not be loaded. This is not an empty or ready checklist."}
          </p>
        </section>
      </div>
    );
  }

  const session = await currentSession();
  const canSign = session.kind === "ok" && session.user.role === "owner";
  const noticeText = notice && Object.hasOwn(NOTICES, notice) ? NOTICES[notice] : null;

  return (
    <div className="stack stack-lg">
      {noticeText ? (
        <p className="form-hint" role="status">
          {noticeText}
        </p>
      ) : null}
      <PilotScreen
        canSign={canSign}
        checklistAction={signPilotChecklistAction}
        monitoring={monitoring}
        stageAction={recordPilotChannelStageAction}
        status={status}
      />
    </div>
  );
}
