import {
  ShadowFeedbackForm,
  ShadowGoNoGoForm,
  ShadowIntakeForm,
  ShadowReportForm,
} from "@/components/shadow-forms";
import { feedbackForIntake, formatPercentBps, formatUtc } from "@/lib/shadow";
import type {
  BoundShadowAction,
  ShadowAction,
  ShadowData,
} from "@/lib/shadow-state";

export function ShadowScreen({
  canSign,
  data,
  feedbackAction,
  goNoGoAction,
  intakeAction,
  reportAction,
}: {
  canSign: boolean;
  data: ShadowData;
  feedbackAction: BoundShadowAction;
  goNoGoAction: ShadowAction;
  intakeAction: ShadowAction;
  reportAction: ShadowAction;
}) {
  const { checklist, history } = data.goNoGo;
  const defaultWeekStart =
    data.intakes.length > 0
      ? mondayOf(new Date(data.intakes[0].occurred_at))
      : mondayOf(new Date());

  return (
    <div className="stack stack-lg">
      <header className="page-header">
        <p className="eyebrow">Shadow run</p>
        <h1>30-day shadow run</h1>
        <p className="lede">
          Copy real inquiries in read-only, record what staff actually did, and review weekly
          reports. In shadow mode nothing is sent to customers or suppliers.
        </p>
      </header>

      <ShadowIntakeForm action={intakeAction} />

      <section aria-labelledby="shadow-intakes-heading" className="stack">
        <header className="section-header">
          <h2 id="shadow-intakes-heading">Recorded intakes</h2>
          <span className="count">{data.intakes.length}</span>
        </header>
        {data.intakes.length === 0 ? (
          <p className="card">No inquiries have been copied into the shadow run yet.</p>
        ) : (
          <ul className="shadow-intake-list">
            {data.intakes.map((intake) => {
              const feedback = feedbackForIntake(data.feedback, intake.id);
              return (
                <li className="card shadow-intake" key={intake.id}>
                  <header className="section-header">
                    <h3>
                      {intake.channel} · {intake.external_id}
                    </h3>
                    <span className={`pill ${feedback ? "" : "pill-high"}`}>
                      {feedback ? "Feedback recorded" : "Needs feedback"}
                    </span>
                  </header>
                  <p className="review-fineprint">
                    {intake.intake_method} · occurred {formatUtc(intake.occurred_at)} · intake{" "}
                    {intake.id.slice(0, 8)}
                  </p>
                  {feedback ? (
                    <dl className="meta">
                      <div>
                        <dt>Accuracy</dt>
                        <dd>{feedback.accuracy}</dd>
                      </div>
                      <div>
                        <dt>Actual action</dt>
                        <dd>{feedback.actual_action}</dd>
                      </div>
                      <div>
                        <dt>Staff time</dt>
                        <dd>
                          {feedback.staff_minutes} min
                          {feedback.system_seconds !== null
                            ? ` · system ${feedback.system_seconds} s`
                            : ""}
                        </dd>
                      </div>
                      <div>
                        <dt>Near miss</dt>
                        <dd>
                          {feedback.near_miss
                            ? `Yes - ${feedback.near_miss_detail ?? "no detail"}`
                            : "No"}
                        </dd>
                      </div>
                      {feedback.staff_total_paise !== null &&
                      feedback.system_total_paise !== null ? (
                        <div>
                          <dt>Price comparison</dt>
                          <dd>
                            staff {feedback.staff_total_paise} paise vs system{" "}
                            {feedback.system_total_paise} paise ({feedback.currency})
                          </dd>
                        </div>
                      ) : null}
                    </dl>
                  ) : (
                    <p>No staff feedback recorded yet.</p>
                  )}
                  <details>
                    <summary>{feedback ? "Update feedback" : "Record feedback"}</summary>
                    <ShadowFeedbackForm
                      action={feedbackAction}
                      existing={feedback}
                      intakeId={intake.id}
                      key={feedback?.id ?? `new-${intake.id}`}
                    />
                  </details>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section aria-labelledby="shadow-reports-heading" className="stack">
        <header className="section-header">
          <h2 id="shadow-reports-heading">Weekly review reports</h2>
          <span className="count">{data.reports.length}</span>
        </header>
        <ShadowReportForm action={reportAction} defaultWeekStart={defaultWeekStart} />
        {data.reports.length === 0 ? (
          <p className="card">No weekly reports have been generated yet.</p>
        ) : (
          <ul className="shadow-report-list">
            {data.reports.map((report) => (
              <li className="card shadow-report-card" key={report.id}>
                <header className="section-header">
                  <h3>
                    Week of {report.period_start} to {report.period_end}
                  </h3>
                  <span className="tag">generated {formatUtc(report.generated_at)}</span>
                </header>
                <dl className="meta">
                  <div>
                    <dt>Intakes</dt>
                    <dd>{report.summary.intake_count}</dd>
                  </div>
                  <div>
                    <dt>Feedback</dt>
                    <dd>
                      {report.summary.feedback_count} (
                      {formatPercentBps(report.summary.feedback_coverage_bps)} coverage)
                    </dd>
                  </div>
                  <div>
                    <dt>Near misses</dt>
                    <dd>{report.summary.near_miss_count}</dd>
                  </div>
                  <div>
                    <dt>Outbound audit events</dt>
                    <dd>{report.summary.outbound_event_count}</dd>
                  </div>
                  <div>
                    <dt>Staff minutes</dt>
                    <dd>{report.summary.staff_minutes_total}</dd>
                  </div>
                </dl>
                <details>
                  <summary>Report content</summary>
                  <pre className="shadow-report">{report.content}</pre>
                </details>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="shadow-checklist-heading" className="stack">
        <header className="section-header">
          <h2 id="shadow-checklist-heading">Go/no-go checklist</h2>
          <span className={`pill ${checklist.ready ? "" : "pill-high"}`}>
            {checklist.ready ? "Ready" : "Not ready"}
          </span>
        </header>
        <div className="card stack">
          <ul className="shadow-checklist">
            {checklist.items.map((item) => (
              <li key={item.key}>
                <div>
                  <strong>{item.label}</strong>
                  <p className="review-fineprint">{item.detail}</p>
                </div>
                <span className={`pill ${item.passed ? "" : "pill-urgent"}`}>
                  {item.passed ? "Pass" : "Not met"}
                </span>
              </li>
            ))}
          </ul>
          <p className="review-fineprint">
            Window {checklist.window_days} of {checklist.required_window_days} days ·{" "}
            {checklist.intake_count} of {checklist.required_intakes} intakes ·{" "}
            {checklist.feedback_count} feedback record(s) · {checklist.outbound_event_count}{" "}
            outbound audit event(s) · checked {formatUtc(checklist.checked_at)}
          </p>
        </div>
        <ShadowGoNoGoForm action={goNoGoAction} canSign={canSign} ready={checklist.ready} />
        <section aria-labelledby="shadow-history-heading" className="stack">
          <h3 id="shadow-history-heading">Sign-off history</h3>
          {history.length === 0 ? (
            <p className="card">No go/no-go decision has been signed yet.</p>
          ) : (
            <ul className="shadow-history">
              {history.map((row) => (
                <li className="card" key={row.id}>
                  <header className="section-header">
                    <h4>{row.decision}</h4>
                    <span className="tag">{formatUtc(row.signed_at)}</span>
                  </header>
                  {row.notes ? <p>{row.notes}</p> : null}
                  <p className="review-fineprint">
                    Signed by {row.signed_by.slice(0, 8)} · checklist ready:{" "}
                    {String(row.checklist.ready ?? "unknown")}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </section>
      </section>
    </div>
  );
}

function mondayOf(value: Date): string {
  if (Number.isNaN(value.getTime())) {
    return "";
  }
  const date = new Date(
    Date.UTC(value.getUTCFullYear(), value.getUTCMonth(), value.getUTCDate()),
  );
  const day = date.getUTCDay();
  const diff = day === 0 ? -6 : 1 - day;
  date.setUTCDate(date.getUTCDate() + diff);
  return date.toISOString().slice(0, 10);
}
