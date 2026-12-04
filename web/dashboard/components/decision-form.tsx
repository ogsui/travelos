"use client";

import { useState } from "react";
import { useActionState } from "react";

import { INITIAL_DECISION_STATE, type DecisionAction } from "@/lib/decision";

export function DecisionForm({ action }: { action: DecisionAction }) {
  const [state, formAction, pending] = useActionState(action, INITIAL_DECISION_STATE);
  // Controlled: a failed action re-renders and resets the form, and the
  // reviewer must not have to retype a long reason to try again.
  const [reason, setReason] = useState("");

  return (
    <form action={formAction} aria-labelledby="decision-heading" className="card stack decision-form">
      <h2 id="decision-heading">Decide</h2>
      {state.message ? (
        <p className="form-error" role="alert">
          {state.message}
        </p>
      ) : null}
      <div className="field">
        <label htmlFor="decision-reason">Reason</label>
        <textarea
          id="decision-reason"
          maxLength={2000}
          name="reason"
          onChange={(event) => setReason(event.target.value)}
          rows={3}
          value={reason}
          aria-describedby="decision-help"
        />
        <p className="field-help" id="decision-help">
          A reason is required to reject. The API checks your role and the four-eyes rules when you
          decide.
        </p>
      </div>
      <div className="decision-actions">
        <button className="button" disabled={pending} name="decision" type="submit" value="approve">
          {pending ? "Submitting…" : "Approve"}
        </button>
        <button
          className="button button-danger"
          disabled={pending}
          name="decision"
          type="submit"
          value="reject"
        >
          Reject
        </button>
      </div>
    </form>
  );
}
