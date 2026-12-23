"use client";

import { useActionState, useId } from "react";

import {
  INITIAL_PILOT_STATE,
  PILOT_CHANNELS,
  PILOT_EVIDENCE_FIELDS,
  PILOT_SCOPE_FIELDS,
  PILOT_STAGE_STATUSES,
  type PilotAction,
} from "@/lib/pilot-state";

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

export function PilotChecklistForm({ action }: { action: PilotAction }) {
  const [state, formAction, pending] = useActionState(action, INITIAL_PILOT_STATE);
  const base = useId();

  return (
    <form action={formAction} className="card stack" aria-labelledby="pilot-checklist-heading">
      <h2 id="pilot-checklist-heading">Sign go-live evidence</h2>
      <p className="field-help">
        Enter owner-supplied references (document or ticket pointers) for every item. No legal
        wording, credentials or customer data belongs here. Signing does not enable live mode by
        itself; the API still checks every gate at startup.
      </p>
      <ErrorAlert message={state.message} />
      <fieldset className="pilot-fieldset">
        <legend>Pilot scope</legend>
        <div className="shadow-form-grid">
          {PILOT_SCOPE_FIELDS.map((item) => (
            <div className="field" key={item.key}>
              <label htmlFor={`${base}-scope-${item.key}`}>{item.label}</label>
              {item.key === "channel" ? (
                <select
                  defaultValue=""
                  id={`${base}-scope-${item.key}`}
                  name={`scope_${item.key}`}
                  required
                >
                  <option value="">Select channel</option>
                  {PILOT_CHANNELS.map((channel) => (
                    <option key={channel} value={channel}>
                      {channel}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  id={`${base}-scope-${item.key}`}
                  maxLength={300}
                  name={`scope_${item.key}`}
                  required
                  type="text"
                />
              )}
            </div>
          ))}
        </div>
      </fieldset>
      <fieldset className="pilot-fieldset">
        <legend>Go-live checklist references</legend>
        <div className="shadow-form-grid">
          {PILOT_EVIDENCE_FIELDS.map((item) => (
            <div className="field" key={item.key}>
              <label htmlFor={`${base}-${item.key}`}>{item.label}</label>
              <input
                id={`${base}-${item.key}`}
                maxLength={300}
                name={item.key}
                required
                type="text"
              />
            </div>
          ))}
        </div>
      </fieldset>
      <button className="button" disabled={pending} type="submit">
        {pending ? "Signing…" : "Sign go-live checklist"}
      </button>
    </form>
  );
}

export function PilotChannelStageForm({ action }: { action: PilotAction }) {
  const [state, formAction, pending] = useActionState(action, INITIAL_PILOT_STATE);
  const base = useId();

  return (
    <form action={formAction} className="card stack" aria-labelledby="pilot-stage-heading">
      <h2 id="pilot-stage-heading">Record a channel stage</h2>
      <p className="field-help">
        Records the owner&apos;s staged rollout decision. It never changes a kill switch or sends
        anything; the deployment switch and the approved database flag must both be enabled
        separately.
      </p>
      <ErrorAlert message={state.message} />
      <div className="shadow-form-grid">
        <div className="field">
          <label htmlFor={`${base}-channel`}>Channel</label>
          <select defaultValue="email" id={`${base}-channel`} name="channel" required>
            {PILOT_CHANNELS.map((channel) => (
              <option key={channel} value={channel}>
                {channel}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${base}-order`}>Stage order</label>
          <input defaultValue="1" id={`${base}-order`} max={20} min={1} name="stage_order" required type="number" />
        </div>
        <div className="field">
          <label htmlFor={`${base}-status`}>Status</label>
          <select defaultValue="planned" id={`${base}-status`} name="status" required>
            {PILOT_STAGE_STATUSES.map((status) => (
              <option key={status} value={status}>
                {status}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${base}-evidence`}>Evidence reference</label>
          <input id={`${base}-evidence`} maxLength={300} name="evidence_ref" required type="text" />
        </div>
      </div>
      <button className="button" disabled={pending} type="submit">
        {pending ? "Recording…" : "Record stage"}
      </button>
    </form>
  );
}
