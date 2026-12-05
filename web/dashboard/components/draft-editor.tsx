"use client";

import { useState } from "react";
import { useActionState } from "react";

import { INITIAL_SAVE_STATE, type BoundSaveAction } from "@/lib/save";

export function DraftEditor({
  action,
  body,
  id,
}: {
  action: BoundSaveAction;
  body: string;
  id: string;
}) {
  const [state, formAction, pending] = useActionState(action.bind(null, id), INITIAL_SAVE_STATE);
  const [value, setValue] = useState(body);

  return (
    <form action={formAction} className="stack draft-editor">
      {state.message ? (
        <p className="form-error" role="alert">
          {state.message}
        </p>
      ) : null}
      <div className="field">
        <label htmlFor={`draft-${id}`}>Edit message</label>
        <textarea
          id={`draft-${id}`}
          maxLength={4000}
          name="body"
          onChange={(event) => setValue(event.target.value)}
          rows={6}
          value={value}
          aria-describedby="draft-help"
        />
        <p className="field-help" id="draft-help">
          Saving does not send a message. Customer-facing messages are still approved first.
        </p>
      </div>
      <button className="button" disabled={pending} type="submit">
        {pending ? "Saving…" : "Save draft"}
      </button>
    </form>
  );
}
