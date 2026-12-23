import Link from "next/link";
import { redirect } from "next/navigation";

import {
  createShadowIntakeAction,
  generateShadowReportAction,
  saveShadowFeedbackAction,
  signShadowGoNoGoAction,
} from "@/app/actions";
import { ShadowScreen } from "@/components/shadow";
import { ApiError } from "@/lib/api";
import { currentSession, getSessionToken } from "@/lib/session";
import { loadShadowData } from "@/lib/shadow";
import type { ShadowData } from "@/lib/shadow-state";

export const metadata = {
  title: "Shadow run - TravelOS",
};

const NOTICES: Record<string, string> = {
  intake: "Inquiry copied into the shadow run.",
  duplicate: "That inquiry was already in the shadow run.",
  feedback: "Staff feedback saved.",
  report: "Weekly report generated.",
  report_regenerated: "Weekly report regenerated.",
  no_go: "No-go decision signed.",
  go: "Go decision signed.",
};

export default async function ShadowPage({
  searchParams,
}: {
  searchParams: Promise<{ notice?: string }>;
}) {
  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }
  const { notice } = await searchParams;

  let data: ShadowData;
  try {
    data = await loadShadowData(token);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      redirect("/login");
    }
    const denied = error instanceof ApiError && error.status === 403;
    const modeRequired = error instanceof ApiError && error.code === "shadow_mode_required";
    return (
      <div className="stack stack-lg">
        <header className="page-header">
          <p className="eyebrow">Shadow run</p>
          <h1>
            {denied
              ? "Shadow run unavailable"
              : modeRequired
                ? "Shadow mode required"
                : "Shadow run unavailable"}
          </h1>
        </header>
        <section aria-labelledby="shadow-error" className="card">
          <h2 id="shadow-error">Nothing is shown</h2>
          <p>
            {denied
              ? "Your role cannot view the shadow run. No intakes, reports or sign-offs are displayed."
              : modeRequired
                ? "Shadow-run tools work only when the API runs with MODE=shadow. Nothing is shown or changed."
                : "The shadow run could not be loaded, so no intakes, reports or sign-offs are displayed. This is not an empty run."}
          </p>
          <Link className="button" href="/shadow">
            Try again
          </Link>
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
      <ShadowScreen
        canSign={canSign}
        data={data}
        feedbackAction={saveShadowFeedbackAction}
        goNoGoAction={signShadowGoNoGoAction}
        intakeAction={createShadowIntakeAction}
        reportAction={generateShadowReportAction}
      />
    </div>
  );
}
