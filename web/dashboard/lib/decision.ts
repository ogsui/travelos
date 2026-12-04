/** Shared decision contracts. Types only, safe to import from client code. */

export type DecisionState = {
  status: "idle" | "error";
  message?: string;
};

export type DecisionAction = (
  state: DecisionState,
  formData: FormData,
) => Promise<DecisionState>;

export const INITIAL_DECISION_STATE: DecisionState = { status: "idle" };
