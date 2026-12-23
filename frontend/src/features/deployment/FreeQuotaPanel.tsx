import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { Callout, StatusPill } from "../../components/ui";
import { dateLabel, QuotaCard } from "./QuotaCard";
import type { FreeUsage } from "./types";

export function providerLabel(provider: string) {
  switch (provider) {
    case "smtp": return t`SMTP`;
    case "resend": return t`Resend`;
    case "postmark": return t`Postmark`;
    case "ses": return t`Amazon SES`;
    case "brevo": return t`Brevo`;
    case "mailgun": return t`Mailgun`;
    case "sendgrid": return t`SendGrid`;
    default: return t`Unknown`;
  }
}

type EmailAccount = NonNullable<FreeUsage["email_accounts"]>[number];

// Named placeholders only (line-web-02-r2 F7, P2-F21): the catalogue carries `{accepted}`, never `{0}`.
function accountTotalsText({ accepted, reserved, uncertain }: EmailAccount) {
  return t`Accepted today: ${accepted}. Reserved: ${reserved}. Uncertain: ${uncertain}.`;
}

function accountCapsText({ daily_cap, monthly_charged: charged, monthly_cap, reset_timezone: zone }: EmailAccount, unknown: string) {
  const daily = daily_cap ?? unknown;
  const monthly = monthly_cap ?? unknown;
  return t`Daily cap: ${daily}. Month charged: ${charged} / ${monthly}. Reset timezone: ${zone}.`;
}

export function FreeQuotaPanel({ usage }: { usage: FreeUsage }) {
  const [now, setNow] = useState(Date.now);
  const [receivedAt, setReceivedAt] = useState(Date.now);
  useEffect(() => { setReceivedAt(Date.now()); setNow(Date.now()); }, [usage]);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, []);
  const completed = usage.tick.last_completed_at ? Date.parse(usage.tick.last_completed_at) : NaN;
  const interval = usage.tick.interval_seconds;
  // The server measures age at request time. Add time spent on this screen rather
  // than assuming the operator's clock agrees with the database clock.
  const serverAge = usage.tick.age_seconds;
  const seconds = Number.isFinite(completed) && serverAge !== null && Number.isFinite(serverAge) && serverAge >= 0
    ? serverAge + Math.max(0, now - receivedAt) / 1000 : null;
  const age = seconds === null ? null : Math.floor(seconds / 60);
  const stale = usage.tick.state === "late" || usage.tick.state === "failed" || usage.tick.state === "unknown" || usage.tick.state === "never" || seconds === null
    || !Number.isFinite(interval) || interval <= 0 || seconds > interval * 3;
  const tickLabel = usage.tick.state === "failed" ? t`Task failure` : usage.tick.state === "late" ? t`Overdue`
    : usage.tick.state === "never" && !usage.tick.last_completed_at ? t`Never run`
    : age === null || usage.tick.state === "unknown" ? t`Unknown completion` : stale ? t`Overdue` : t`Recent completion`;
  const unknown = t`Unknown`;
  const minutes = age ?? unknown;
  const contact = dateLabel(usage.tick.last_contact_at);
  const failed = usage.tick.failed_tasks ?? unknown;
  const intervalMinutes = Math.round(interval / 60);
  const intervalText = Number.isFinite(interval) && intervalMinutes > 0
    ? plural(intervalMinutes, { one: "# minute", other: "# minutes" }) : unknown;
  const emailVisible = usage.visibility === "deployment" || usage.email.scope === "tenant";
  const pendingEmail = emailVisible ? usage.email_pending ?? t`Unknown` : t`Contact your operator`;
  const uncertainEmail = emailVisible ? usage.email_uncertain ?? t`Unknown` : t`Contact your operator`;
  return <section className="grid gap-4" aria-label={t`Free hosting usage`}>
    <div className="grid gap-3 @2xl:grid-cols-3">
      {usage.visibility === "deployment" && usage.database ? <QuotaCard label={t`Database usage`} sample={usage.database} /> : null}
      {usage.visibility === "deployment" || usage.objects.scope === "tenant" ? <QuotaCard label={t`Object storage usage`} sample={usage.objects} /> : null}
      {usage.visibility === "deployment" || usage.email.scope === "tenant" ? <QuotaCard label={t`Email accepted today`} sample={usage.email} /> : null}
    </div>
    <p className="text-sm text-muted">{t`Application totals may omit other workloads on a shared provider account. Pending email: ${pendingEmail}. Uncertain email: ${uncertainEmail}. Check the provider account for its reset timezone and monthly allowance. Accepted sends are distinct from inbox delivery; uncertain sends remain reserved.`}</p>
    {usage.email_accounts?.map((account) => <div key={account.label} className="rounded-xl border border-line bg-panel p-4 text-sm">
      <h3 className="font-semibold">{account.label} ({providerLabel(account.provider)})</h3>
      <p>{accountTotalsText(account)}</p>
      <p>{accountCapsText(account, unknown)}</p>
      <p className="text-muted">{account.provider_usage_known ? t`Other provider workloads: Included.` : t`Other provider workloads: Unknown; check the provider account.`}</p>
    </div>)}
    {(usage.notification_uncertain ?? 0) > 0 ? <Callout size="inline" tone="warn" lead={t`Some notification outcomes are uncertain.`}
      body={plural(ph({ notificationUncertain: usage.notification_uncertain ?? 0 }), {
        one: "# delivery claim needs operator review with provider evidence. Elapsed time cannot prove it was not accepted.",
        other: "# delivery claims need operator review with provider evidence. Elapsed time cannot prove they were not accepted.",
      })} /> : null}
    <div className="rounded-xl border border-line bg-panel p-4">
      <div className="flex flex-wrap items-center gap-3"><h3 className="font-semibold text-ink">{t`Scheduled work`}</h3>
        <StatusPill tone={stale ? "warn" : "neutral"} label={tickLabel} /></div>
      <p className="mt-2 text-sm text-ink">{t`Minutes since last successful tick: ${minutes}. Configured interval: ${intervalText}.`}</p>
      <p className="mt-1 text-sm text-muted">{t`Last trigger contact: ${contact}. Failed tasks: ${failed}.`}</p>
      {stale ? <p className="mt-2 text-sm text-ink">{t`Ask the operator to check the trigger, provider pause status and job failures. Contact alone does not prove successful progress.`}</p> : null}
    </div>
    {(usage.tick.failed_tasks ?? 0) > 0 ? <Callout size="inline" tone="danger" lead={t`Some scheduled work failed.`}
      body={t`Review job failures and backlog even if the trigger connected recently.`} /> : null}
  </section>;
}
