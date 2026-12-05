"use client";

import { useActionState } from "react";

import { INITIAL_FLAG_STATE, type BoundFlagAction } from "@/lib/save";

export function FlagToggle({
  action,
  enabled,
  flagKey,
}: {
  action: BoundFlagAction;
  enabled: boolean;
  flagKey: string;
}) {
  const [state, formAction, pending] = useActionState(
    action.bind(null, flagKey, !enabled),
    INITIAL_FLAG_STATE,
  );

  return (
    <form action={formAction} className="flag-form">
      {state.message ? (
        <p className="form-error" role="alert">
          {state.message}
        </p>
      ) : null}
      <button className="button" disabled={pending} type="submit">
        {pending ? "Saving…" : enabled ? "Turn off" : "Turn on"}
      </button>
    </form>
  );
}
