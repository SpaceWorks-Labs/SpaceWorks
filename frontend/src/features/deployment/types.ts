import type { DeploymentSummary as ApiDeploymentSummary, UsageSample as ApiUsageSample } from "../../generated/api";

/** Wire projection from backend/cloud_contracts/usage.py. Authorized and scoped by the server. Taken from the generated
 *  schema so a renamed or dropped server field fails to compile instead of breaking the screen (P2-F18, line-web-02-r3 F21). */
export type UsageSample = ApiUsageSample;
export type FreeUsage = {
  profile: "free";
  visibility: "deployment" | "tenant";
  database: UsageSample | null;
  objects: UsageSample;
  email: UsageSample;
  email_pending: number | null;
  email_uncertain: number | null;
  notification_uncertain?: number;
  email_accounts?: Array<{
    label: string; provider: string; accepted: number; reserved: number; uncertain: number;
    daily_cap: number | null; monthly_cap: number | null; monthly_charged: number;
    reset_timezone: string; provider_usage_known: boolean;
  }>;
  tick: {
    last_completed_at: string | null;
    last_contact_at: string | null;
    age_seconds: number | null;
    interval_seconds: number;
    state: "ok" | "late" | "never" | "failed" | "unknown";
    failed_tasks: number;
  };
  notices: string[];
};
export type DeploymentNoticeData = {
  mode: "host" | "managed";
  profile: "full" | "free";
  scanner: "none" | "clamav";
  media_validation_available: boolean;
};
/** The deployment-scope summary, from the generated schema (P2-F18). Its notice fields are `DeploymentNoticeData`. */
export type DeploymentSummary = ApiDeploymentSummary;
export type TenantDeploymentSummary = DeploymentNoticeData & {
  scope: "tenant";
  objects?: UsageSample;
  deployment_warning: boolean;
};
