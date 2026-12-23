import { PilotChannelStageForm, PilotChecklistForm } from "@/components/pilot-forms";
import type { PilotAction, PilotMonitoring, PilotStatus } from "@/lib/pilot-state";

export function PilotScreen({
  canSign,
  checklistAction,
  monitoring,
  stageAction,
  status,
}: {
  canSign: boolean;
  checklistAction: PilotAction;
  monitoring: PilotMonitoring;
  stageAction: PilotAction;
  status: PilotStatus;
}) {
  const failedLocked = status.locked_actions.filter((item) => !item.verified);

  return (
    <div className="stack stack-lg">
      <header className="page-header">
        <p className="eyebrow">Pilot</p>
        <h1>Live pilot readiness &amp; monitoring</h1>
        <p className="lede">
          Live mode refuses to start until every recorded go-live gate passes. The first two weeks
          run with all customer-facing actions at A1, one staged channel and a human rollback plan.
        </p>
      </header>

      <section aria-labelledby="pilot-readiness-heading" className="stack">
        <header className="section-header">
          <h2 id="pilot-readiness-heading">Go-live checklist</h2>
          <span className={`pill ${status.ready ? "" : "pill-urgent"}`}>
            {status.ready ? "Ready" : "Not ready"}
          </span>
        </header>
        <p className="review-fineprint">
          {status.checklist
            ? `Signed by ${status.checklist.signed_by.slice(0, 8)} · digest ${status.checklist.digest.slice(0, 12)} · ${status.checklist.item_count} evidence references`
            : "No owner go-live checklist has been signed yet."}
        </p>
        <ul className="shadow-checklist">
          {status.items.map((item) => (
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
        {status.autonomy_violations.length > 0 ? (
          <p className="form-error" role="alert">
            Autonomy violations: {status.autonomy_violations.join("; ")}
          </p>
        ) : null}
        {canSign ? (
          <PilotChecklistForm action={checklistAction} />
        ) : (
          <p className="form-hint" role="status">
            Only the owner can sign go-live evidence or record channel stages.
          </p>
        )}
      </section>

      <section aria-labelledby="pilot-locked-heading" className="stack">
        <header className="section-header">
          <h2 id="pilot-locked-heading">LOCKED action verification</h2>
          <span className="count">{status.locked_actions.length}</span>
        </header>
        <p className="review-fineprint">
          Catalogue ceilings cannot be raised by configuration or an approval request.
        </p>
        {failedLocked.length > 0 ? (
          <p className="form-error" role="alert">
            Unverified LOCKED actions: {failedLocked.map((item) => item.action_type).join(", ")}
          </p>
        ) : null}
        <div className="card table-scroll">
          <table className="pilot-table">
            <thead>
              <tr>
                <th scope="col">Action</th>
                <th scope="col">Catalogue level</th>
                <th scope="col">Stored level</th>
                <th scope="col">Decision</th>
                <th scope="col">Verified</th>
              </tr>
            </thead>
            <tbody>
              {status.locked_actions.map((item) => (
                <tr key={item.action_type}>
                  <td>{item.action_type}</td>
                  <td>{item.default_level}</td>
                  <td>{item.stored_level ?? "default"}</td>
                  <td>{item.decision}</td>
                  <td>{item.verified ? "Yes" : "No"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="pilot-channels-heading" className="stack">
        <header className="section-header">
          <h2 id="pilot-channels-heading">Staged channel enablement</h2>
          <span className="count">{status.channels.length}</span>
        </header>
        <p className="review-fineprint">
          Active channel flags:{" "}
          {monitoring.active_channel_flags.length > 0
            ? monitoring.active_channel_flags.join(", ")
            : "none effective"}
          . Rollback plan: docs/PILOT_ROLLBACK_PLAN.md.
        </p>
        {status.channels.length === 0 ? (
          <p className="card">No channel stage has been recorded yet.</p>
        ) : (
          <ul className="shadow-history">
            {status.channels.map((row) => (
              <li className="card" key={row.channel}>
                <header className="section-header">
                  <h3>
                    Stage {row.stage_order}: {row.channel}
                  </h3>
                  <span className={`pill ${row.status === "enabled" ? "" : "pill-high"}`}>
                    {row.status}
                  </span>
                </header>
                <p className="review-fineprint">
                  Evidence {row.evidence_ref} · decided by {row.decided_by.slice(0, 8)}
                </p>
              </li>
            ))}
          </ul>
        )}
        {canSign ? <PilotChannelStageForm action={stageAction} /> : null}
      </section>

      <section aria-labelledby="pilot-monitoring-heading" className="stack">
        <header className="section-header">
          <h2 id="pilot-monitoring-heading">First two weeks of the pilot</h2>
          <span className="tag">
            {monitoring.period_start} to {monitoring.period_end} ({monitoring.window_days} days)
          </span>
        </header>
        <dl className="meta card">
          <div>
            <dt>Pending approvals</dt>
            <dd>{monitoring.pending_approvals}</dd>
          </div>
          <div>
            <dt>Decided approvals</dt>
            <dd>{monitoring.decided_approvals}</dd>
          </div>
          <div>
            <dt>Open human tasks</dt>
            <dd>{monitoring.open_human_tasks}</dd>
          </div>
          <div>
            <dt>Open ops alerts</dt>
            <dd>{monitoring.open_ops_alerts}</dd>
          </div>
          <div>
            <dt>Auto-approved LOCKED actions</dt>
            <dd>{monitoring.auto_approved_locked_actions}</dd>
          </div>
          <div>
            <dt>Outbound audit events</dt>
            <dd>{sumCounts(monitoring.outbound_audit_events)}</dd>
          </div>
          <div>
            <dt>Incident-free verdict</dt>
            <dd>Not measured — {monitoring.incident_free_note}</dd>
          </div>
        </dl>
        <p className="field-help">
          These are recorded counts over the monitoring window, not an automatic pass/fail. The
          owner reviews incidents, near-misses and staff feedback before widening scope.
        </p>
      </section>
    </div>
  );
}

function sumCounts(counts: Record<string, number>): number {
  return Object.values(counts).reduce((total, value) => total + value, 0);
}
