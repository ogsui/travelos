"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";

import { ApiError } from "@/lib/api";
import type { LoginState } from "@/lib/auth";
import type { DecisionState } from "@/lib/decision";
import { setFlag } from "@/lib/flags";
import { updateDraft } from "@/lib/inbox";
import {
  recordPilotChannelStage,
  signPilotChecklist,
} from "@/lib/pilot";
import {
  PILOT_CHANNELS,
  PILOT_EVIDENCE_FIELDS,
  PILOT_SCOPE_FIELDS,
  PILOT_STAGE_STATUSES,
  type PilotAction,
  type PilotActionState,
} from "@/lib/pilot-state";
import { submitDecision } from "@/lib/review";
import type { SaveState } from "@/lib/save";
import type { FlagState } from "@/lib/save";
import { clearSession, getSessionToken, login, logout, storeSession } from "@/lib/session";
import {
  createShadowIntake,
  generateShadowReport,
  saveShadowFeedback,
  signShadowGoNoGo,
} from "@/lib/shadow";
import {
  SHADOW_ACCURACY,
  SHADOW_CHANNELS,
  type BoundShadowAction,
  type ShadowAction,
  type ShadowActionState,
} from "@/lib/shadow-state";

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

function shadowFailure(error: unknown): ShadowActionState {
  if (!(error instanceof ApiError)) {
    return { status: "error", message: GENERIC_ERROR };
  }
  const messages: Record<string, string> = {
    shadow_mode_required: "Shadow-run tools work only when the API runs in shadow mode.",
    shadow_validation_failed: "Check the form: some values are missing or invalid.",
    shadow_not_found: "That shadow-run record no longer exists.",
    shadow_checklist_incomplete:
      "The go/no-go checklist is not ready, so a go decision cannot be signed yet.",
    shadow_conflict: "This message already exists outside the shadow run.",
    shadow_permission_denied: "Your role cannot perform this shadow-run action.",
    permission_denied: "Your role cannot perform this shadow-run action.",
    api_unavailable: UNAVAILABLE_ERROR,
    api_not_configured: UNAVAILABLE_ERROR,
  };
  const known = Object.hasOwn(messages, error.code) ? messages[error.code] : undefined;
  return {
    status: "error",
    message: known ?? `The API refused the shadow-run action (${error.code}).`,
  };
}

function optionalText(formData: FormData, name: string, maxLength: number): string | null {
  const value = field(formData, name, maxLength);
  return value ? value : null;
}

function optionalNonNegativeInt(
  formData: FormData,
  name: string,
): { ok: true; value: number | null } | { ok: false } {
  const raw = field(formData, name, 20);
  if (!raw) {
    return { ok: true, value: null };
  }
  if (!/^\d+$/.test(raw)) {
    return { ok: false };
  }
  const value = Number(raw);
  if (!Number.isSafeInteger(value)) {
    return { ok: false };
  }
  return { ok: true, value };
}

function utcIso(value: string): string | null {
  if (!value) {
    return null;
  }
  let candidate = value;
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(candidate)) {
    candidate = `${candidate}:00Z`;
  } else if (!candidate.endsWith("Z") && !/[+-]\d{2}:\d{2}$/.test(candidate)) {
    candidate = `${candidate}Z`;
  }
  const parsed = new Date(candidate);
  return Number.isNaN(parsed.getTime()) ? null : parsed.toISOString();
}

export async function createShadowIntakeAction(
  _previous: ShadowActionState,
  formData: FormData,
): Promise<ShadowActionState> {
  const channel = field(formData, "channel", 30);
  const intakeMethod = field(formData, "intake_method", 20);
  const externalId = field(formData, "external_id", 255);
  const body = field(formData, "body", 100_000, false);
  const occurredAt = utcIso(field(formData, "occurred_at", 40));

  if (!SHADOW_CHANNELS.includes(channel as (typeof SHADOW_CHANNELS)[number])) {
    return { status: "error", message: "Choose a supported channel." };
  }
  if (intakeMethod !== "forwarded" && intakeMethod !== "mirror") {
    return { status: "error", message: "Choose forwarded or mirror." };
  }
  if (!externalId) {
    return { status: "error", message: "Enter the external message ID." };
  }
  if (!body.trim()) {
    return { status: "error", message: "Paste the inquiry text before copying it in." };
  }
  if (!occurredAt) {
    return { status: "error", message: "Enter when the inquiry occurred (UTC)." };
  }

  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }
  let duplicate = false;
  try {
    const created = await createShadowIntake(token, {
      channel,
      external_id: externalId,
      body,
      occurred_at: occurredAt,
      intake_method: intakeMethod,
    });
    duplicate = created.duplicate;
  } catch (error) {
    return shadowFailure(error);
  }
  revalidatePath("/shadow");
  redirect(`/shadow?notice=${duplicate ? "duplicate" : "intake"}`);
}

export const saveShadowFeedbackAction: BoundShadowAction = async (
  intakeId,
  _previous,
  formData,
) => {
  const accuracy = field(formData, "accuracy", 30);
  const actualAction = field(formData, "actual_action", 4_000, false);
  const changedWhat = optionalText(formData, "changed_what", 2_000);
  const changeReason = optionalText(formData, "change_reason", 2_000);
  const nearMiss = formData.get("near_miss") === "on";
  const nearMissDetail = optionalText(formData, "near_miss_detail", 2_000);
  const staffMinutes = optionalNonNegativeInt(formData, "staff_minutes");
  const systemSeconds = optionalNonNegativeInt(formData, "system_seconds");
  const staffTotal = optionalNonNegativeInt(formData, "staff_total_paise");
  const systemTotal = optionalNonNegativeInt(formData, "system_total_paise");
  const currencyRaw = field(formData, "currency", 3).toUpperCase();

  if (!SHADOW_ACCURACY.includes(accuracy as (typeof SHADOW_ACCURACY)[number])) {
    return { status: "error", message: "Choose an accuracy value." };
  }
  if (!actualAction.trim()) {
    return { status: "error", message: "Describe what staff actually did." };
  }
  if ((changedWhat === null) !== (changeReason === null)) {
    return {
      status: "error",
      message: "Changed what and change reason must be entered together.",
    };
  }
  if (nearMiss && !nearMissDetail) {
    return { status: "error", message: "Describe the near miss." };
  }
  if (!staffMinutes.ok || staffMinutes.value === null) {
    return { status: "error", message: "Staff minutes must be a whole number of 0 or more." };
  }
  if (!systemSeconds.ok) {
    return { status: "error", message: "System seconds must be a whole number of 0 or more." };
  }
  if (!staffTotal.ok || !systemTotal.ok) {
    return { status: "error", message: "Price totals must be whole paise of 0 or more." };
  }
  const totalsProvided = [
    staffTotal.value,
    systemTotal.value,
    currencyRaw || null,
  ].filter((value) => value !== null).length;
  if (totalsProvided !== 0 && totalsProvided !== 3) {
    return {
      status: "error",
      message: "Enter both paise totals and a three-letter currency together.",
    };
  }
  if (totalsProvided === 3 && !/^[A-Z]{3}$/.test(currencyRaw)) {
    return { status: "error", message: "Currency must be a three-letter code such as INR." };
  }

  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }
  try {
    await saveShadowFeedback(token, intakeId, {
      accuracy,
      actual_action: actualAction,
      changed_what: changedWhat,
      change_reason: changeReason,
      near_miss: nearMiss,
      near_miss_detail: nearMiss ? nearMissDetail : null,
      staff_minutes: staffMinutes.value,
      system_seconds: systemSeconds.value,
      staff_total_paise: staffTotal.value,
      system_total_paise: systemTotal.value,
      currency: totalsProvided === 3 ? currencyRaw : null,
    });
  } catch (error) {
    return shadowFailure(error);
  }
  revalidatePath("/shadow");
  redirect("/shadow?notice=feedback");
};

export const generateShadowReportAction: ShadowAction = async (_previous, formData) => {
  const weekStart = field(formData, "week_start", 10);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(weekStart)) {
    return { status: "error", message: "Choose the Monday that starts the week." };
  }

  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }
  let regenerated = false;
  try {
    const result = await generateShadowReport(token, weekStart);
    regenerated = result.regenerated;
  } catch (error) {
    return shadowFailure(error);
  }
  revalidatePath("/shadow");
  redirect(`/shadow?notice=${regenerated ? "report_regenerated" : "report"}`);
};

export const signShadowGoNoGoAction: ShadowAction = async (_previous, formData) => {
  const decision = field(formData, "decision", 10);
  const notes = optionalText(formData, "notes", 4_000);
  if (decision !== "go" && decision !== "no_go") {
    return { status: "error", message: "Choose go or no-go." };
  }

  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }
  try {
    await signShadowGoNoGo(token, decision, notes);
  } catch (error) {
    return shadowFailure(error);
  }
  revalidatePath("/shadow");
  redirect(`/shadow?notice=${decision}`);
};

function pilotFailure(error: unknown): PilotActionState {
  if (!(error instanceof ApiError)) {
    return { status: "error", message: GENERIC_ERROR };
  }
  const messages: Record<string, string> = {
    pilot_validation_failed: "Check the form: every evidence reference is required.",
    pilot_permission_denied: "Only the owner can sign go-live evidence or stage channels.",
    pilot_conflict: "That channel stage conflicts with the recorded rollout order.",
    pilot_not_ready: "The live readiness checklist is not complete.",
    permission_denied: "Your role cannot perform this pilot action.",
    api_unavailable: UNAVAILABLE_ERROR,
    api_not_configured: UNAVAILABLE_ERROR,
  };
  const known = Object.hasOwn(messages, error.code) ? messages[error.code] : undefined;
  return {
    status: "error",
    message: known ?? `The API refused the pilot action (${error.code}).`,
  };
}

export const signPilotChecklistAction: PilotAction = async (_previous, formData) => {
  const items: Record<string, string> = {};
  for (const item of PILOT_EVIDENCE_FIELDS) {
    const value = field(formData, item.key, 300);
    if (!value) {
      return { status: "error", message: "Every go-live checklist item needs an evidence reference." };
    }
    items[item.key] = value;
  }
  const scope: Record<string, string> = {};
  for (const item of PILOT_SCOPE_FIELDS) {
    const value = field(formData, `scope_${item.key}`, 300);
    if (!value) {
      return { status: "error", message: "Every pilot scope field needs an evidence reference." };
    }
    scope[item.key] = value;
  }
  if (!PILOT_CHANNELS.includes(scope.channel as (typeof PILOT_CHANNELS)[number])) {
    return { status: "error", message: "Choose a supported pilot channel." };
  }

  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }
  try {
    await signPilotChecklist(token, items, scope);
  } catch (error) {
    return pilotFailure(error);
  }
  revalidatePath("/pilot");
  redirect("/pilot?notice=checklist");
};

export const recordPilotChannelStageAction: PilotAction = async (_previous, formData) => {
  const channel = field(formData, "channel", 40);
  const stageOrderRaw = field(formData, "stage_order", 4);
  const status = field(formData, "status", 20);
  const evidenceRef = field(formData, "evidence_ref", 300);

  if (!PILOT_CHANNELS.includes(channel as (typeof PILOT_CHANNELS)[number])) {
    return { status: "error", message: "Choose a supported channel." };
  }
  if (!/^\d+$/.test(stageOrderRaw) || !Number.isSafeInteger(Number(stageOrderRaw))) {
    return { status: "error", message: "Stage order must be a whole number from 1 to 20." };
  }
  if (!PILOT_STAGE_STATUSES.includes(status as (typeof PILOT_STAGE_STATUSES)[number])) {
    return { status: "error", message: "Choose planned, enabled or rolled_back." };
  }
  if (!evidenceRef) {
    return { status: "error", message: "Enter the owner's evidence reference." };
  }

  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }
  try {
    await recordPilotChannelStage(token, {
      channel,
      stage_order: Number(stageOrderRaw),
      status,
      evidence_ref: evidenceRef,
    });
  } catch (error) {
    return pilotFailure(error);
  }
  revalidatePath("/pilot");
  redirect("/pilot?notice=channel");
};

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
