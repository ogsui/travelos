"use client";

import { useActionState, useId } from "react";

import {
  INITIAL_SHADOW_STATE,
  SHADOW_ACCURACY,
  SHADOW_CHANNELS,
  type BoundShadowAction,
  type ShadowAction,
  type ShadowFeedback,
} from "@/lib/shadow-state";

function ErrorAlert({ message }: { message?: string }) {
  if (!message) {
    return null;
  }
  return (
    <p className="form-error" role="alert">
      {message}
    </p>
  );
}

export function ShadowIntakeForm({ action }: { action: ShadowAction }) {
  const [state, formAction, pending] = useActionState(action, INITIAL_SHADOW_STATE);
  const base = useId();

  return (
    <form action={formAction} className="card stack" aria-labelledby="shadow-intake-heading">
      <h2 id="shadow-intake-heading">Copy in an inquiry</h2>
      <p className="field-help">
        Copies an inquiry into the read-only shadow run. Nothing is sent to the customer or
        supplier.
      </p>
      <ErrorAlert message={state.message} />
      <div className="shadow-form-grid">
        <div className="field">
          <label htmlFor={`${base}-channel`}>Channel</label>
          <select defaultValue="email" id={`${base}-channel`} name="channel" required>
            {SHADOW_CHANNELS.map((channel) => (
              <option key={channel} value={channel}>
                {channel}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${base}-method`}>Intake method</label>
          <select defaultValue="forwarded" id={`${base}-method`} name="intake_method" required>
            <option value="forwarded">forwarded</option>
            <option value="mirror">mirror</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${base}-external`}>External ID</label>
          <input
            id={`${base}-external`}
            maxLength={255}
            name="external_id"
            required
            type="text"
          />
        </div>
        <div className="field">
          <label htmlFor={`${base}-occurred`}>Occurred at (UTC)</label>
          <input
            aria-describedby={`${base}-occurred-help`}
            id={`${base}-occurred`}
            name="occurred_at"
            required
            type="datetime-local"
          />
          <p className="field-help" id={`${base}-occurred-help`}>
            Enter the original inquiry time in UTC.
          </p>
        </div>
      </div>
      <div className="field">
        <label htmlFor={`${base}-body`}>Message body</label>
        <textarea
          id={`${base}-body`}
          maxLength={100_000}
          name="body"
          required
          rows={5}
        />
      </div>
      <button className="button" disabled={pending} type="submit">
        {pending ? "Copying…" : "Copy inquiry"}
      </button>
    </form>
  );
}

export function ShadowFeedbackForm({
  action,
  existing,
  intakeId,
}: {
  action: BoundShadowAction;
  existing?: ShadowFeedback;
  intakeId: string;
}) {
  const [state, formAction, pending] = useActionState(
    action.bind(null, intakeId),
    INITIAL_SHADOW_STATE,
  );
  const base = useId();

  return (
    <form action={formAction} className="stack" aria-label={`Staff feedback for intake ${intakeId}`}>
      <ErrorAlert message={state.message} />
      <div className="shadow-form-grid">
        <div className="field">
          <label htmlFor={`${base}-accuracy`}>Accuracy</label>
          <select
            defaultValue={existing?.accuracy ?? "accurate"}
            id={`${base}-accuracy`}
            name="accuracy"
            required
          >
            {SHADOW_ACCURACY.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${base}-minutes`}>Staff minutes</label>
          <input
            defaultValue={existing?.staff_minutes ?? ""}
            id={`${base}-minutes`}
            min={0}
            name="staff_minutes"
            required
            type="number"
          />
        </div>
        <div className="field">
          <label htmlFor={`${base}-seconds`}>System seconds</label>
          <input
            defaultValue={existing?.system_seconds ?? ""}
            id={`${base}-seconds`}
            min={0}
            name="system_seconds"
            type="number"
          />
        </div>
      </div>
      <div className="field">
        <label htmlFor={`${base}-action`}>Actual action</label>
        <textarea
          defaultValue={existing?.actual_action ?? ""}
          id={`${base}-action`}
          maxLength={4_000}
          name="actual_action"
          required
          rows={3}
        />
      </div>
      <div className="shadow-form-grid">
        <div className="field">
          <label htmlFor={`${base}-changed`}>Changed what</label>
          <textarea
            defaultValue={existing?.changed_what ?? ""}
            id={`${base}-changed`}
            maxLength={2_000}
            name="changed_what"
            rows={2}
          />
        </div>
        <div className="field">
          <label htmlFor={`${base}-reason`}>Change reason</label>
          <textarea
            defaultValue={existing?.change_reason ?? ""}
            id={`${base}-reason`}
            maxLength={2_000}
            name="change_reason"
            rows={2}
          />
        </div>
      </div>
      <div className="checkbox-field">
        <input
          defaultChecked={existing?.near_miss ?? false}
          id={`${base}-near-miss`}
          name="near_miss"
          type="checkbox"
        />
        <label htmlFor={`${base}-near-miss`}>Near miss</label>
      </div>
      <div className="field">
        <label htmlFor={`${base}-near-detail`}>Near miss detail</label>
        <textarea
          defaultValue={existing?.near_miss_detail ?? ""}
          id={`${base}-near-detail`}
          maxLength={2_000}
          name="near_miss_detail"
          rows={2}
        />
      </div>
      <div className="shadow-form-grid">
        <div className="field">
          <label htmlFor={`${base}-staff-total`}>Staff total (paise)</label>
          <input
            defaultValue={existing?.staff_total_paise ?? ""}
            id={`${base}-staff-total`}
            min={0}
            name="staff_total_paise"
            type="number"
          />
        </div>
        <div className="field">
          <label htmlFor={`${base}-system-total`}>System total (paise)</label>
          <input
            defaultValue={existing?.system_total_paise ?? ""}
            id={`${base}-system-total`}
            min={0}
            name="system_total_paise"
            type="number"
          />
        </div>
        <div className="field">
          <label htmlFor={`${base}-currency`}>Currency</label>
          <input
            defaultValue={existing?.currency ?? ""}
            id={`${base}-currency`}
            maxLength={3}
            name="currency"
            placeholder="INR"
            type="text"
          />
        </div>
      </div>
      <button className="button" disabled={pending} type="submit">
        {pending ? "Saving…" : existing ? "Update feedback" : "Save feedback"}
      </button>
    </form>
  );
}

export function ShadowReportForm({
  action,
  defaultWeekStart,
}: {
  action: ShadowAction;
  defaultWeekStart: string;
}) {
  const [state, formAction, pending] = useActionState(action, INITIAL_SHADOW_STATE);
  const base = useId();

  return (
    <form action={formAction} className="card stack" aria-labelledby="shadow-report-heading">
      <h2 id="shadow-report-heading">Generate a weekly report</h2>
      <p className="field-help">
        Aggregates only data already recorded for one Monday-to-Monday UTC week. Regenerating
        replaces that week&apos;s stored report.
      </p>
      <ErrorAlert message={state.message} />
      <div className="field">
        <label htmlFor={`${base}-week`}>Week start (Monday)</label>
        <input
          defaultValue={defaultWeekStart}
          id={`${base}-week`}
          name="week_start"
          required
          type="date"
        />
      </div>
      <button className="button" disabled={pending} type="submit">
        {pending ? "Generating…" : "Generate weekly report"}
      </button>
    </form>
  );
}

export function ShadowGoNoGoForm({
  action,
  canSign,
  ready,
}: {
  action: ShadowAction;
  canSign: boolean;
  ready: boolean;
}) {
  const [state, formAction, pending] = useActionState(action, INITIAL_SHADOW_STATE);
  const base = useId();

  if (!canSign) {
    return (
      <p className="form-hint" role="status">
        Only the owner can sign the go/no-go decision.
      </p>
    );
  }

  return (
    <form action={formAction} className="card stack" aria-labelledby="shadow-signoff-heading">
      <h2 id="shadow-signoff-heading">Owner sign-off</h2>
      <p className="field-help">
        A go decision requires every checklist gate to pass. No-go can be signed at any time.
        History is append-only.
      </p>
      <ErrorAlert message={state.message} />
      <div className="field">
        <label htmlFor={`${base}-notes`}>Decision notes</label>
        <textarea id={`${base}-notes`} maxLength={4_000} name="notes" rows={3} />
      </div>
      <div className="decision-actions">
        <button
          className="button button-danger"
          disabled={pending}
          name="decision"
          type="submit"
          value="no_go"
        >
          Sign no-go
        </button>
        <button
          className="button"
          disabled={pending || !ready}
          name="decision"
          type="submit"
          value="go"
        >
          Sign go
        </button>
      </div>
      {!ready ? (
        <p className="field-help">Go is available once every checklist gate passes.</p>
      ) : null}
    </form>
  );
}
