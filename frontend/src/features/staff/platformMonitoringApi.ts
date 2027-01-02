import type { CurrencyUsage } from "./platformSpaces/limitsApi";
import { currencyUsageAmount } from "./platformSpaces/LimitRowView";
import { formatLocale } from "../../lib/format";
import { staffRequest } from "../../lib/api";

export type CheckStatus = "ok" | "warn" | "error";
export type ResourceUsage = { key: string; label: string; amounts?: CurrencyUsage[] | null; used: number | null; limit: number | null; unit: "bytes" | "count" | "amount" };
export type TenantUsage = { makerspace_id: number; managed: boolean; resources: ResourceUsage[] };
export type Problem = { key: string; status: CheckStatus; message: string; fix_url: string; makerspace_id: number | null };
export type Problems = { checked_at: string; status: CheckStatus; results: Problem[] };
import type { DeploymentSummary } from "../deployment/types";
import type { PlatformBackupHealth } from "../../generated/api";

export type PlatformDashboard = {
  deployment?: DeploymentSummary;
  checked_at: string;
  tenants_by_state: Record<string, number>;
  usage_totals: Record<string, number>;
  tenants: { id: number; name: string; slug: string; reports_enabled: boolean; usage: TenantUsage }[];
  backup: { status: string; status_label?: string; automatic_enabled: boolean; last_success_at: string | null } & Pick<PlatformBackupHealth, "files_missing">;
  offsite: { name: string; state: string; verified_at: string | null; has_error: boolean }[];
  scheduler: { name: string; cadence_minutes: number; last_run_at: string | null; status: CheckStatus }[];
  failed_deliveries: { email: number; notifications: number };
};

// These routes are hand-written until the coordinator regenerates the schema.
export const getPlatformDashboard = () => staffRequest<PlatformDashboard>("/admin/platform/dashboard");
export const getPlatformProblems = () => staffRequest<Problems>("/admin/platform/problems");
export const getTenantUsage = (id: number) => staffRequest<TenantUsage>(`/admin/makerspace/${id}/usage`);

export function resourceUsed(row: { amounts?: CurrencyUsage[] | null; used: number | null; unit?: ResourceUsage["unit"] }) {
  return row.amounts?.length ? row.amounts.map(item => currencyUsageAmount(item.currency, item.used)).join(" · ")
    : usageAmount(row.used, row.unit ?? "count");
}

export function usageAmount(value: number | null, unit: ResourceUsage["unit"]) {
  if (value === null) return "Unavailable";
  return unit === "bytes" ? `${(value / 1024 ** 2).toLocaleString(formatLocale(), { maximumFractionDigits: 1 })} MiB` : value.toLocaleString(formatLocale());
}

export function monitoringDate(value: string | null) {
  return value ? new Date(value).toLocaleString(formatLocale()) : "No execution recorded";
}
