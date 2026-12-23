/** Server-side loaders and API calls for the 30-day shadow run. */

import { apiRequest } from "@/lib/api";
import type {
  ShadowData,
  ShadowFeedback,
  ShadowGoNoGo,
  ShadowGoNoGoState,
  ShadowIntake,
  ShadowWeeklyReport,
} from "@/lib/shadow-state";

export type ShadowIntakePayload = {
  channel: string;
  external_id: string;
  body: string;
  occurred_at: string;
  intake_method: string;
};

export type ShadowFeedbackPayload = {
  accuracy: string;
  actual_action: string;
  changed_what: string | null;
  change_reason: string | null;
  near_miss: boolean;
  near_miss_detail: string | null;
  staff_minutes: number;
  system_seconds: number | null;
  staff_total_paise: number | null;
  system_total_paise: number | null;
  currency: string | null;
};

export type ShadowReportGenerated = {
  report: ShadowWeeklyReport;
  regenerated: boolean;
};

export async function loadShadowData(token: string): Promise<ShadowData> {
  const [intakes, feedback, reports, goNoGo] = await Promise.all([
    apiRequest<ShadowIntake[]>("/shadow/intakes", { token }),
    apiRequest<ShadowFeedback[]>("/shadow/feedback", { token }),
    apiRequest<ShadowWeeklyReport[]>("/shadow/reports", { token }),
    apiRequest<ShadowGoNoGoState>("/shadow/go-no-go", { token }),
  ]);
  return { intakes, feedback, reports, goNoGo };
}

export async function createShadowIntake(
  token: string,
  payload: ShadowIntakePayload,
): Promise<ShadowIntake & { duplicate: boolean }> {
  return apiRequest<ShadowIntake & { duplicate: boolean }>("/shadow/intakes", {
    method: "POST",
    token,
    body: payload,
  });
}

export async function saveShadowFeedback(
  token: string,
  intakeId: string,
  payload: ShadowFeedbackPayload,
): Promise<ShadowFeedback> {
  return apiRequest<ShadowFeedback>(
    `/shadow/intakes/${encodeURIComponent(intakeId)}/feedback`,
    { method: "POST", token, body: payload },
  );
}

export async function generateShadowReport(
  token: string,
  weekStart: string,
): Promise<ShadowReportGenerated> {
  return apiRequest<ShadowReportGenerated>("/shadow/reports", {
    method: "POST",
    token,
    body: { week_start: weekStart },
  });
}

export async function signShadowGoNoGo(
  token: string,
  decision: "go" | "no_go",
  notes: string | null,
): Promise<ShadowGoNoGo> {
  return apiRequest<ShadowGoNoGo>("/shadow/go-no-go", {
    method: "POST",
    token,
    body: { decision, notes },
  });
}

export function feedbackForIntake(
  feedback: ShadowFeedback[],
  intakeId: string,
): ShadowFeedback | undefined {
  return feedback.find((item) => item.intake_id === intakeId);
}

export function formatUtc(value: string | null): string {
  if (!value) {
    return "—";
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return `${parsed.toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

export function formatPercentBps(bps: number): string {
  const whole = Math.floor(bps / 100);
  const fraction = Math.abs(bps % 100);
  return `${whole}.${String(fraction).padStart(2, "0")}%`;
}
