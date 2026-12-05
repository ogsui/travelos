"use server";

import { redirect } from "next/navigation";

import { ApiError } from "@/lib/api";
import type { LoginState } from "@/lib/auth";
import type { DecisionState } from "@/lib/decision";
import { setFlag } from "@/lib/flags";
import { updateDraft } from "@/lib/inbox";
import { submitDecision } from "@/lib/review";
import type { SaveState } from "@/lib/save";
import type { FlagState } from "@/lib/save";
import { clearSession, getSessionToken, login, logout, storeSession } from "@/lib/session";

const GENERIC_ERROR = "Something went wrong. Try again.";
const UNAVAILABLE_ERROR = "The API is unavailable. Try again shortly.";

function field(formData: FormData, name: string, maxLength: number, trim = true): string {
  const value = formData.get(name);
  if (typeof value !== "string") {
    return "";
  }
  return (trim ? value.trim() : value).slice(0, maxLength);
}

function failure(error: unknown): LoginState {
  if (!(error instanceof ApiError)) {
    return { status: "error", message: GENERIC_ERROR };
  }
  switch (error.code) {
    case "mfa_required":
      return {
        status: "mfa_required",
        message: "Enter the 6-digit code from your authenticator app.",
      };
    case "invalid_mfa_code":
      return { status: "mfa_required", message: "That code is not valid. Try again." };
    case "invalid_credentials":
      return { status: "error", message: "Email or password is incorrect." };
    case "mfa_enrollment_required":
      return {
        status: "error",
        message: "This account must enrol MFA before signing in. Ask the owner to enrol it.",
      };
    case "api_unavailable":
    case "api_not_configured":
      return { status: "error", message: UNAVAILABLE_ERROR };
    default:
      return { status: "error", message: GENERIC_ERROR };
  }
}

export async function loginAction(_previous: LoginState, formData: FormData): Promise<LoginState> {
  const email = field(formData, "email", 320);
  const password = field(formData, "password", 1_024, false);
  const totpCode = field(formData, "totp_code", 10);

  if (!email || !password) {
    return { status: "error", message: "Enter your email and password." };
  }

  try {
    const response = await login({ email, password, totpCode: totpCode || undefined });
    await storeSession(response);
  } catch (error) {
    return failure(error);
  }

  redirect("/");
}

function decisionFailure(error: unknown): DecisionState {
  if (!(error instanceof ApiError)) {
    return { status: "error", message: GENERIC_ERROR };
  }
  const messages: Record<string, string> = {
    self_approval_forbidden: "You cannot decide your own request.",
    approval_permission_denied: "Your role cannot decide this approval.",
    distinct_reviewer_required: "A second reviewer is required before this can be decided.",
    approval_not_pending: "This approval has already been decided.",
    reason_required: "A reason is required to reject.",
    policy_locked: "This action is locked by the approval policy.",
    approval_not_found: "This approval no longer exists.",
    api_unavailable: UNAVAILABLE_ERROR,
    api_not_configured: UNAVAILABLE_ERROR,
  };
  const known = Object.hasOwn(messages, error.code) ? messages[error.code] : undefined;
  return {
    status: "error",
    message: known ?? `The API refused the decision (${error.code}).`,
  };
}

export async function decideApprovalAction(
  id: string,
  _previous: DecisionState,
  formData: FormData,
): Promise<DecisionState> {
  const decision = field(formData, "decision", 10);
  const reason = field(formData, "reason", 2_000);

  if (decision !== "approve" && decision !== "reject") {
    return { status: "error", message: "Choose approve or reject." };
  }
  if (decision === "reject" && !reason) {
    return { status: "error", message: "A reason is required to reject." };
  }

  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }
  try {
    await submitDecision(token, id, decision, reason || null);
  } catch (error) {
    return decisionFailure(error);
  }
  redirect(`/approvals?decided=${decision}`);
}

function saveFailure(error: unknown): SaveState {
  if (!(error instanceof ApiError)) {
    return { status: "error", message: GENERIC_ERROR };
  }
  const messages: Record<string, string> = {
    draft_not_editable: "This draft can no longer be edited.",
    invalid_draft_body: "The message must be 1–4000 characters of text.",
    draft_unchanged: "Nothing changed, so nothing was saved.",
    draft_not_found: "This draft no longer exists.",
    api_unavailable: UNAVAILABLE_ERROR,
    api_not_configured: UNAVAILABLE_ERROR,
  };
  const known = Object.hasOwn(messages, error.code) ? messages[error.code] : undefined;
  return { status: "error", message: known ?? `The API refused the edit (${error.code}).` };
}

export async function saveDraftAction(
  id: string,
  _previous: SaveState,
  formData: FormData,
): Promise<SaveState> {
  const body = field(formData, "body", 4_000, false);
  if (!body.trim()) {
    return { status: "error", message: "Enter a message before saving." };
  }

  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }
  try {
    await updateDraft(token, id, body);
  } catch (error) {
    return saveFailure(error);
  }
  redirect(`/inbox?saved=${encodeURIComponent(id)}`);
}

function flagFailure(error: unknown): FlagState {
  if (!(error instanceof ApiError)) {
    return { status: "error", message: GENERIC_ERROR };
  }
  const messages: Record<string, string> = {
    unknown_kill_switch: "That switch is not known to the API.",
    permission_denied: "Your role cannot change kill switches.",
    api_unavailable: UNAVAILABLE_ERROR,
    api_not_configured: UNAVAILABLE_ERROR,
  };
  const known = Object.hasOwn(messages, error.code) ? messages[error.code] : undefined;
  return { status: "error", message: known ?? `The API refused the change (${error.code}).` };
}

export async function setFlagAction(
  key: string,
  enabled: boolean,
  _previous: FlagState,
  _formData: FormData,
): Promise<FlagState> {
  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }
  try {
    await setFlag(token, key, enabled);
  } catch (error) {
    return flagFailure(error);
  }
  redirect(`/controls?saved=${encodeURIComponent(key)}`);
}

export async function logoutAction(): Promise<void> {
  const token = await getSessionToken();
  if (token) {
    try {
      await logout(token);
    } catch {
      // The local cookie is cleared even when the API cannot be reached; the
      // server-side session then expires on its own.
    }
  }
  await clearSession();
  redirect("/login");
}
