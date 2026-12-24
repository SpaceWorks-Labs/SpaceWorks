import { formatLocale } from "../../lib/format";
import { useMemberUnits } from "./units/unitsApi";
import { ph, t } from "@lingui/core/macro";
import { consoleSessionHref } from "../../lib/api/sessionContext";
import { ModuleAnalytics } from "./panels/ModuleAnalytics";
import { SettingsQueryState } from "./SettingsQueryState";
import { ErrorBlock } from "../../components/ui";
import { SettingsRow } from "../../components/ui";
import type React from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import type { ApiPath } from "../../generated/api";
import { StatusPill as Badge, Metric } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import { type ChatDestinationsHealth, IntegrationHealthRooms } from "./IntegrationHealthRooms";
import type { Makerspace } from "./StaffPanels";
import { staffTabPath } from "./staffTabs";

import { DeploymentPanel } from "../deployment/DeploymentPanel";
import type { TenantDeploymentSummary } from "../deployment/types";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable } from "../../lib/api/errors";
import { prefersReducedMotion } from "../../lib/motion";

type HealthStatus = "ok" | "warn" | "error" | "unknown";

type SectionHealth = {
  status?: HealthStatus;
  detail?: string;
};

type IntegrationHealth = {
  deployment?: TenantDeploymentSummary;
  status: Exclude<HealthStatus, "unknown">;
  email: SectionHealth & {
    total?: number;
    pending?: number;
    sent?: number;
    failed?: number;
    stalled?: number;
    last_failure?: {
      created_at: string;
      subject: string;
      error: string;
      stream: string;
    } | null;
  };
  deliveries_by_stream: SectionHealth & {
    hardware?: string | null;
    printing?: string | null;
  };
  smtp: SectionHealth & { configured?: boolean };
  telegram: SectionHealth & { configured?: boolean };
  sms?: SectionHealth & { configured?: boolean };
  native_push?: SectionHealth & {
    configured?: boolean;
    enabled?: boolean;
    failed?: number;
    last_failure?: { error: string; at: string } | null;
  };
  chat_destinations?: ChatDestinationsHealth;
  worker: SectionHealth & {
    broker_configured?: boolean;
    eager?: boolean;
    last_seen?: string | null;
    stale?: boolean;
  };
};

const integrationHealthPath: ApiPath = "/api/v1/admin/makerspace/{makerspace_id}/integration-health";

export function IntegrationHealthPanel({ makerspace, isSuperadmin = false }: { makerspace: Makerspace; isSuperadmin?: boolean }) {
  const unitLimited = useMemberUnits(makerspace.id).data?.scoped === true;
  const health = useQuery({
    queryKey: ["integration-health", makerspace.id],
    queryFn: () =>
      staffRequest<IntegrationHealth>(
        integrationHealthPath
          .replace("/api/v1", "")
          .replace("{makerspace_id}", String(makerspace.id)),
      ),
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
  });
  const data = health.data;

  return (
    // A failed background refresh keeps the last known readings; only a first load blanks the row.
    <SettingsQueryState query={{ isLoading: health.isLoading, error: health.data ? null : health.error, refetch: health.refetch }} resource={t`integration health`}><SettingsRow label={t`Integration health`} helper={t`Check connected services and delivery before sending alerts.`}><div className="@container grid min-w-0 gap-4">
      {data?.deployment ? <DeploymentPanel data={data.deployment} /> : null}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">

            <Badge label="" tone={statusTone(data?.status ?? "unknown")}>{statusLabel(data?.status)}</Badge>
          </div>
          {health.isLoading ? <LogoLoader label={t`Loading integration health…`} size={48} className="min-h-16 py-3" /> : null}
          {health.error ? <ErrorBlock error={isRetryable(health.error) ? (new Error(t`Couldn't load integration health. Try again.`)) : health.error} onRetry={isRetryable(health.error) ? () => { void health.refetch(); } : undefined} /> : null}
        </div>
        <div className="flex flex-wrap gap-2">
          {unitLimited ? null : <Link className="desk-button" to={consoleSessionHref(staffTabPath("email-logs", false, makerspace.slug))}>{t`Delivery log`}</Link>}
          {/* The Telegram card (superadmin only) sits on this same page, so jump to it in place. */}
          {isSuperadmin ? <button className="desk-button" type="button" onClick={() => {
            const card = document.getElementById("telegram-settings");
            card?.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "start" });
            card?.focus({ preventScroll: true });
          }}>{t`Telegram test`}</button> : null}
        </div>
      </div>

      <ModuleAnalytics makerspace={makerspace} tab="communications" />
      {data ? (
        <div className="mt-4 grid gap-3 @3xl:grid-cols-2">
          <HealthBlock title={t`Email`} status={data.email.status} detail={data.email.detail}>
            <div className="grid grid-cols-2 gap-2 text-sm @md:grid-cols-5">
              <Metric label={t`Total`} value={data.email.total} />
              <Metric label={t`Pending`} value={data.email.pending} />
              <Metric label={t`Sent`} value={data.email.sent} />
              <Metric label={t`Failed`} value={data.email.failed} danger={(data.email.failed ?? 0) > 0} />
              <Metric label={t`Stalled`} value={data.email.stalled} danger={(data.email.stalled ?? 0) > 0} />
            </div>
            <div className="mt-3 rounded-md border border-line bg-surface p-3 text-sm">
              {data.email.last_failure ? (
                <>
                  <p className="font-semibold text-ink">{data.email.last_failure.subject || t`Last failure`}</p>
                  <p className="mt-1 text-xs text-muted">
                    {t`${ph({ stream: data.email.last_failure.stream || t`email` })} - ${ph({ when: relativeTime(data.email.last_failure.created_at) })}`}
                  </p>
                  <p className="mt-2 break-words text-muted">{data.email.last_failure.error || t`No error detail.`}</p>
                </>
              ) : (
                <p className="text-muted">{t`No failed deliveries.`}</p>
              )}
            </div>
          </HealthBlock>

          <HealthBlock title={t`Deliveries by stream`} status={data.deliveries_by_stream.status} detail={data.deliveries_by_stream.detail}>
            <div className="grid gap-2 @sm:grid-cols-2">
              <StreamDelivery label={t`Hardware`} value={data.deliveries_by_stream.hardware} />
              <StreamDelivery label={t`Printing`} value={data.deliveries_by_stream.printing} />
            </div>
          </HealthBlock>

          <HealthBlock title="SMTP" status={data.smtp.status} detail={data.smtp.detail}>
            <ConfiguredBadge configured={data.smtp.configured} />
          </HealthBlock>

          <HealthBlock title={t`Telegram`} status={data.telegram.status} detail={data.telegram.detail}>
            <ConfiguredBadge configured={data.telegram.configured} />
          </HealthBlock>

          <HealthBlock title="SMS" status={data.sms?.status} detail={data.sms?.detail}>
            <ConfiguredBadge configured={data.sms?.configured} />
          </HealthBlock>

          <HealthBlock title={t`Native push`} status={data.native_push?.status} detail={data.native_push?.detail}>
            <ConfiguredBadge configured={data.native_push?.configured} />
            <p className="mt-2 text-sm text-muted">{data.native_push?.enabled ? t`Enabled` : t`Disabled for this makerspace`}</p>
            {data.native_push?.last_failure ? <p className="mt-2 break-words text-sm text-danger">
              {t`Last delivery failed: ${ph({ error: data.native_push.last_failure.error || t`No error detail.` })} - ${ph({ when: relativeTime(data.native_push.last_failure.at) })}`}
            </p> : null}
          </HealthBlock>

          <HealthBlock
            title={t`Chat and webhook rooms`}
            status={data.chat_destinations?.status}
            detail={data.chat_destinations?.detail}
            wide
          >
            <IntegrationHealthRooms section={data.chat_destinations} formatTime={relativeTime} />
          </HealthBlock>

          <HealthBlock title={t`Worker`} status={data.worker.status} detail={data.worker.detail} wide>
            <div className="grid grid-cols-2 gap-2 text-sm @md:grid-cols-4">
              <BooleanMetric label={t`Broker`} value={data.worker.broker_configured} trueLabel={t`Configured`} falseLabel={t`Eager only`} />
              <BooleanMetric label={t`Eager`} value={data.worker.eager} trueLabel={t`On`} falseLabel={t`Off`} />
              <BooleanMetric label={t`Stale`} value={data.worker.stale} trueLabel={t`Yes`} falseLabel={t`No`} danger={data.worker.stale} />
              <div className="rounded-md border border-line bg-surface p-3">
                <p className="text-xs font-semibold uppercase text-muted">{t`Last seen`}</p>
                <p className="mt-1 font-semibold text-ink">{data.worker.last_seen ? relativeTime(data.worker.last_seen) : t`Never`}</p>
              </div>
            </div>
          </HealthBlock>
        </div>
      ) : null}
    </div></SettingsRow></SettingsQueryState>
  );
}

function HealthBlock({
  title,
  status,
  detail,
  wide,
  children,
}: {
  title: string;
  status?: HealthStatus;
  detail?: string;
  wide?: boolean;
  children: React.ReactNode;
}) {
  return (
    <section className={`@container min-w-0 rounded-md border border-line bg-bg p-3 ${wide ? "@3xl:col-span-2" : ""}`}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h4 className="font-semibold text-ink">{title}</h4>
        <Badge label="" tone={statusTone(status)}>{statusLabel(status)}</Badge>
      </div>
      {detail ? <p className="mb-3 break-words text-sm text-danger">{detail}</p> : null}
      {children}
    </section>
  );
}

function BooleanMetric({
  label,
  value,
  trueLabel,
  falseLabel,
  danger = false,
}: {
  label: string;
  value?: boolean;
  trueLabel: string;
  falseLabel: string;
  danger?: boolean;
}) {
  return (
    <div className="rounded-md border border-line bg-surface p-3">
      <p className="text-xs font-semibold uppercase text-muted">{label}</p>
      <p className={`mt-1 font-semibold ${danger ? "text-danger" : "text-ink"}`}>{value ? trueLabel : falseLabel}</p>
    </div>
  );
}

function StreamDelivery({ label, value }: { label: string; value?: string | null }) {
  return (
    <div className="rounded-md border border-line bg-surface p-3 text-sm">
      <p className="font-semibold text-ink">{label}</p>
      <p className="mt-1 text-muted">{value ? relativeTime(value) : t`Never sent`}</p>
    </div>
  );
}

function ConfiguredBadge({ configured }: { configured?: boolean }) {
  return <Badge label="" tone={configured ? "success" : "neutral"}>{configured ? t`Configured` : t`Not configured`}</Badge>;
}

function statusTone(status?: HealthStatus) {
  if (status === "ok") return "success";
  if (status === "error") return "danger";
  if (status === "warn" || status === "unknown") return "warn";
  return "neutral";
}

// P7-F3: the API enum is shown through translated words, never a capitalised code.
function statusLabel(status?: HealthStatus) {
  if (status === "ok") return t`OK`;
  if (status === "warn") return t`Warning`;
  if (status === "error") return t`Error`;
  return t`Unknown`;
}

function relativeTime(value: string) {
  const timestamp = new Date(value).getTime();
  if (!Number.isFinite(timestamp)) return t`Unknown`;
  const diffMs = timestamp - Date.now();
  const absMs = Math.abs(diffMs);
  const minute = 60_000;
  const hour = 60 * minute;
  const day = 24 * hour;
  const rtf = new Intl.RelativeTimeFormat(formatLocale(), { numeric: "auto" });
  if (absMs < hour) return rtf.format(Math.round(diffMs / minute), "minute");
  if (absMs < day) return rtf.format(Math.round(diffMs / hour), "hour");
  return rtf.format(Math.round(diffMs / day), "day");
}
