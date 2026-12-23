/** Shared shadow-run contracts and view types. Safe for client bundles. */

export type ShadowActionState = {
  status: "idle" | "error";
  message?: string;
};

export type ShadowAction = (
  state: ShadowActionState,
  formData: FormData,
) => Promise<ShadowActionState>;

export type BoundShadowAction = (
  intakeId: string,
  state: ShadowActionState,
  formData: FormData,
) => Promise<ShadowActionState>;

export const INITIAL_SHADOW_STATE: ShadowActionState = { status: "idle" };

export const SHADOW_CHANNELS = [
  "whatsapp",
  "email",
  "sms",
  "phone",
  "instagram",
  "facebook",
  "google_business",
  "web_form",
] as const;

export const SHADOW_ACCURACY = [
  "accurate",
  "minor_edits",
  "major_edits",
  "incorrect",
  "not_used",
] as const;

export type ShadowIntake = {
  id: string;
  channel: string;
  external_id: string;
  intake_method: string;
  occurred_at: string;
  received_by: string | null;
  message_id: string;
  inquiry_id: string;
  created_at: string;
};

export type ShadowFeedback = {
  id: string;
  intake_id: string;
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
  staff_user_id: string | null;
  recorded_at: string;
};

export type ShadowPriceStats = {
  currency: string;
  compared_count: number;
  exact_count: number;
  exact_bps: number;
  delta_sum_paise: number;
  max_abs_delta_paise: number;
};

export type ShadowReportSummary = {
  week_start: string;
  week_end: string;
  generated_at: string;
  intake_count: number;
  feedback_count: number;
  feedback_coverage_bps: number;
  missing_feedback_count: number;
  accuracy_counts: Record<string, number>;
  accuracy_bps: Record<string, number>;
  price_stats: ShadowPriceStats[];
  staff_minutes_total: number;
  measured_time_count: number;
  system_seconds_total: number | null;
  time_saved_seconds_total: number | null;
  near_miss_count: number;
  changed_count: number;
  outbound_event_count: number;
  outbound_event_counts: Record<string, number>;
};

export type ShadowWeeklyReport = {
  id: string;
  period_start: string;
  period_end: string;
  content: string;
  summary: ShadowReportSummary;
  generated_by: string | null;
  generated_at: string;
};

export type ShadowChecklistItem = {
  key: string;
  label: string;
  passed: boolean;
  detail: string;
};

export type ShadowChecklist = {
  ready: boolean;
  items: ShadowChecklistItem[];
  window_days: number;
  required_window_days: number;
  earliest_intake_at: string | null;
  intake_count: number;
  required_intakes: number;
  feedback_count: number;
  outbound_event_count: number;
  checked_at: string;
};

export type ShadowGoNoGo = {
  id: string;
  decision: string;
  checklist: Record<string, unknown>;
  notes: string | null;
  signed_by: string;
  signed_at: string;
};

export type ShadowGoNoGoState = {
  checklist: ShadowChecklist;
  history: ShadowGoNoGo[];
};

export type ShadowData = {
  intakes: ShadowIntake[];
  feedback: ShadowFeedback[];
  reports: ShadowWeeklyReport[];
  goNoGo: ShadowGoNoGoState;
};
