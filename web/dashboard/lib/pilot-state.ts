/** Shared pilot-readiness contracts and view types. Safe for client bundles. */

export type PilotActionState = {
  status: "idle" | "error";
  message?: string;
};

export type PilotAction = (
  state: PilotActionState,
  formData: FormData,
) => Promise<PilotActionState>;

export const INITIAL_PILOT_STATE: PilotActionState = { status: "idle" };

export const PILOT_EVIDENCE_FIELDS = [
  { key: "accountant_tax_templates", label: "Accountant signed tax tables and invoice templates" },
  { key: "legal_dpdp_review", label: "Lawyer reviewed consent/DPDP/marketing setup" },
  { key: "backup_restore_tested", label: "Backups restore-tested" },
  { key: "kill_switches_rehearsed", label: "Kill switches rehearsed" },
  { key: "on_call_plan", label: "On-call plan" },
  { key: "llm_no_training_agreement", label: "No-training LLM agreement in place" },
  { key: "locked_actions_verified", label: "All LOCKED actions verified in staging" },
  { key: "staff_trained", label: "Staff trained" },
  { key: "customer_disclosures_published", label: "Customer-facing disclosures published" },
  { key: "shadow_go_no_go_signed", label: "Shadow run signed go by the owner" },
  { key: "rollback_rehearsed", label: "Rollback rehearsed" },
  { key: "pilot_scope_approved", label: "Narrow pilot scope approved by the owner" },
  { key: "staged_channel_plan", label: "Staged channel enablement recorded" },
] as const;

export const PILOT_SCOPE_FIELDS = [
  { key: "channel", label: "Single pilot channel" },
  { key: "product_reference", label: "Product scope reference" },
  { key: "staff_reference", label: "Pilot staff roster reference" },
  { key: "owner_reference", label: "Owner scope approval reference" },
] as const;

export const PILOT_STAGE_STATUSES = ["planned", "enabled", "rolled_back"] as const;
export const PILOT_CHANNELS = [
  "whatsapp",
  "email",
  "sms",
  "instagram",
  "facebook",
  "google_business",
  "web_form",
] as const;

export type PilotChecklistItem = {
  key: string;
  label: string;
  passed: boolean;
  detail: string;
};

export type PilotReadiness = {
  ready: boolean;
  items: PilotChecklistItem[];
  missing: string[];
  locked_violations: string[];
  autonomy_violations: string[];
};

export type PilotChecklist = {
  id: string;
  digest: string;
  signed_by: string;
  signed_at: string;
  item_count: number;
  scope: Record<string, string>;
};

export type PilotChannelStage = {
  channel: string;
  stage_order: number;
  status: string;
  evidence_ref: string;
  decided_by: string;
  decided_at: string;
};

export type PilotLockedAction = {
  action_type: string;
  default_level: string;
  max_level: string;
  owner_only: boolean;
  four_eyes: boolean;
  stored_level: string | null;
  decision: string;
  verified: boolean;
};

export type PilotStatus = PilotReadiness & {
  checklist: PilotChecklist | null;
  channels: PilotChannelStage[];
  locked_actions: PilotLockedAction[];
};

export type PilotMonitoring = {
  window_days: number;
  period_start: string;
  period_end: string;
  pending_approvals: number;
  decided_approvals: number;
  open_human_tasks: number;
  open_ops_alerts: number;
  outbound_audit_events: Record<string, number>;
  auto_approved_locked_actions: number;
  active_channel_flags: string[];
  checklist_ready: boolean;
  incident_free: null;
  incident_free_note: string;
};
