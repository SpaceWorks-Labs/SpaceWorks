import { t } from "@lingui/core/macro";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { staffRequest } from "../../../lib/api";
import type { CurrencyUsage } from "../platformSpaces/limitsApi";
import type { HostingInvoice } from "../platformSpaces/plansApi";
import type { Page } from "../platformSpaces/spacesApi";
import { requireUrl, safeExternalUrl } from "../../../lib/urlSafety";

export type PlanLevel = "ok" | "warning" | "limit";
export type SpacePlanUsage = {
  plan: { key: string; name: string; description: string } | null;
  trial_ends_at: string | null;
  read_only_reason: string | null;
  resources: UsageRow[];
  warnings: string[];
  /** Decision 236: false for an own space (no plan, nothing limited). */
  hosted?: boolean;
  /** Decisions 281/284 (every space, own or hosted): platform-credential use and the monthly space quotas. */
  platform_resources?: UsageRow[];
  space_quota_resources?: UsageRow[];
  /** Whether the platform's credentials may serve this space when it has none of its own (default on). */
  platform_switches?: Partial<Record<PlatformSwitch, boolean>>;
  /** Module groups (decision 328a) in the order of the module switch screens; rows carry a matching `group`. */
  groups?: { key: string; label: string }[];
};
export type UsageRow = { amounts?: CurrencyUsage[] | null; key: string; label: string; used: number | null; limit: number | null;
  unit: "bytes" | "count" | "amount" | "per_minute" | (string & {}); percent: number | null; level: PlanLevel; area?: string; group?: string };
export type PlatformSwitch = "email" | "sms" | "whatsapp" | "native_push" | "wallet";
export const spacePlanKey = (makerspaceId: number) => ["space-hosting-plan", makerspaceId] as const;

export function useSpacePlanUsage(makerspaceId: number, enabled: boolean) {
  return useQuery({ queryKey: spacePlanKey(makerspaceId), enabled,
    queryFn: () => staffRequest<SpacePlanUsage>(`/admin/makerspace/${makerspaceId}/hosting-plan`), refetchInterval: 5 * 60_000 });
}

/** Decision 328a: the Space Manager's read-only limits and usage, one row per limited key with module, group and source. */
export type LimitUsageRow = { amounts?: CurrencyUsage[] | null; key: string; label: string; unit: "bytes" | "count" | "amount"; module: string; group: string; limit: number | null;
  used: number | null; percent: number | null; level: PlanLevel; source: "override" | "plan" | "default" | "unlimited" };
export type SpaceLimitsUsageData = { makerspace_id: number; groups: { key: string; label: string }[]; rows: LimitUsageRow[] };
export const spaceLimitsKey = (makerspaceId: number) => ["space-limits-usage", makerspaceId] as const;
export function useSpaceLimitsUsage(makerspaceId: number) {
  return useQuery({ queryKey: spaceLimitsKey(makerspaceId),
    queryFn: () => staffRequest<SpaceLimitsUsageData>(`/admin/makerspace/${makerspaceId}/limits`), refetchInterval: 5 * 60_000 });
}

export function useSpaceInvoices(makerspaceId: number, page: number) {
  return useQuery({ queryKey: ["space-hosting-invoices", makerspaceId, page], placeholderData: keepPreviousData,
    queryFn: () => staffRequest<Page<HostingInvoice>>(`/admin/makerspace/${makerspaceId}/hosting-invoices?page=${page}`) });
}

/** Online payment hands the browser to the provider's hosted checkout. */
export function useInvoiceCheckout(makerspaceId: number) {
  return useMutation({
    mutationFn: (invoiceId: number) => staffRequest<{ url: string }>(`/admin/makerspace/${makerspaceId}/hosting-invoices/${invoiceId}/checkout`,
      { method: "POST", body: "{}" }),
    onSuccess: ({ url }) => window.location.assign(requireUrl(safeExternalUrl(url), t`The checkout address is invalid.`)),
  });
}
