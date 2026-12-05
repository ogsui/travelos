/** Server-side loader and view model for the owner kill-switch panel. */

import { apiRequest } from "@/lib/api";

export type ApiFlag = {
  key: string;
  enabled: boolean;
  source: "operator_kill_switch" | "database" | "default" | string;
  scope: string;
};

export type FlagItem = {
  key: string;
  enabled: boolean;
  editable: boolean;
  note: string;
};

export function toFlag(row: ApiFlag): FlagItem {
  const locked = row.source === "operator_kill_switch";
  return {
    key: row.key,
    enabled: row.enabled,
    editable: !locked,
    note: locked
      ? "Held off by the deployment's operator switch; it cannot be enabled here."
      : row.source === "default"
        ? "No owner decision recorded: this capability stays off."
        : "Owner decision stored in the database.",
  };
}

export async function loadFlags(token: string): Promise<FlagItem[]> {
  const rows = await apiRequest<ApiFlag[]>("/admin/flags", { token });
  return rows.map(toFlag);
}

export async function setFlag(token: string, key: string, enabled: boolean): Promise<void> {
  await apiRequest<void>(`/admin/flags/${encodeURIComponent(key)}`, {
    method: "PUT",
    token,
    body: { enabled },
  });
}
