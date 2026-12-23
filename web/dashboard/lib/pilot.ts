/** Server-side loaders and API calls for the live pilot dashboard. */

import { apiRequest } from "@/lib/api";
import type { PilotChannelStage, PilotChecklist, PilotMonitoring, PilotReadiness, PilotStatus } from "@/lib/pilot-state";

export async function loadPilotStatus(token: string): Promise<PilotStatus> {
  return apiRequest<PilotStatus>("/pilot/status", { token });
}

export async function loadPilotMonitoring(token: string): Promise<PilotMonitoring> {
  return apiRequest<PilotMonitoring>("/pilot/monitoring", { token });
}

export async function signPilotChecklist(
  token: string,
  items: Record<string, string>,
  scope: Record<string, string>,
): Promise<{ checklist: PilotChecklist; readiness: PilotReadiness }> {
  return apiRequest<{ checklist: PilotChecklist; readiness: PilotReadiness }>("/pilot/checklist", {
    method: "POST",
    token,
    body: { items, scope },
  });
}

export async function recordPilotChannelStage(
  token: string,
  payload: {
    channel: string;
    stage_order: number;
    status: string;
    evidence_ref: string;
  },
): Promise<PilotChannelStage> {
  return apiRequest<PilotChannelStage>("/pilot/channels", {
    method: "POST",
    token,
    body: payload,
  });
}
