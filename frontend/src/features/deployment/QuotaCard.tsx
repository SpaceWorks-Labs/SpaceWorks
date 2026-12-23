import { formatDate, formatDateTime, formatNumber } from "../../lib/format";
import { plural, t } from "@lingui/core/macro";
import { StatusPill } from "../../components/ui";
import type { UsageSample } from "./types";

function valid(value: number | null): value is number {
  return value !== null && Number.isFinite(value) && value >= 0;
}
export function formatUsage(value: number | null, unit: UsageSample["unit"]) {
  if (!valid(value)) return t`Unknown`;
  // Named placeholders and a CLDR plural (line-web-02-r2 F7, P2-F21).
  if (unit === "recipients") {
    const count = formatNumber(value);
    return plural(value, { one: `${count} recipient`, other: `${count} recipients` });
  }
  const megabytes = formatNumber(value / 1_000_000, { maximumFractionDigits: 1 });
  return t`${megabytes} MB`;
}
type QuotaLevel = "unknown" | "stale" | "reached" | "near" | "watch" | "within";
function quotaLevel(sample: UsageSample): QuotaLevel {
  if (!valid(sample.used) || !valid(sample.cap) || sample.cap === 0 || !sample.sampled_at
    || !Number.isFinite(Date.parse(sample.sampled_at))) return "unknown";
  if (sample.state === "unknown") return "unknown";
  if (sample.state === "stale") return "stale";
  const ratio = (sample.used + (valid(sample.uncertain) ? sample.uncertain : 0)) / sample.cap;
  return ratio >= 1 ? "reached" : ratio >= 0.9 ? "near" : ratio >= 0.7 ? "watch" : "within";
}
/** The translated state label for a usage sample. */
export function quotaState(sample: UsageSample) {
  switch (quotaLevel(sample)) {
    case "unknown": return t`Unknown`;
    case "stale": return t`Stale`;
    case "reached": return t`Reached`;
    case "near": return t`Near limit`;
    case "watch": return t`Watch usage`;
    default: return t`Within configured cap`;
  }
}
function quotaSourceLabel(source: string) {
  switch (source) {
    case "operator_configuration": return t`Operator configuration`;
    case "tenant_accounted_bytes": return t`Makerspace storage accounting`;
    case "database_sample": return t`Database size sample`;
    case "physical_inventory_with_concurrent_deltas": return t`Object inventory and concurrent changes`;
    case "application_account_reservations": return t`Application email accounting`;
    default: return t`Unknown`;
  }
}
export function QuotaCard({ label, sample }: { label: string; sample: UsageSample }) {
  const level = quotaLevel(sample);
  const state = quotaState(sample);
  const warning = level !== "within";
  const used = formatUsage(sample.used, sample.unit);
  const cap = formatUsage(sample.cap, sample.unit);
  const uncertain = formatUsage(sample.uncertain, sample.unit);
  const usageSource = quotaSourceLabel(sample.source);
  const capSource = quotaSourceLabel(sample.cap_source);
  const capChecked = dateLabel(sample.cap_verified_on, "date");
  const sampled = dateLabel(sample.sampled_at);
  return <section className="min-w-0 rounded-xl border border-line bg-panel p-4" aria-label={label}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="font-semibold text-ink">{label}</h3>
      <StatusPill tone={level === "reached" ? "danger" : warning ? "warn" : "neutral"} label={state} />
    </div>
    <p className="mt-3 text-ink">{t`${used} / ${cap}`}</p>
    <p className="mt-1 text-sm text-muted">{t`Uncertain or reserved: ${uncertain}. Included when evaluating the cap.`}</p>
    <p className="mt-2 text-xs text-muted">{t`Usage source: ${usageSource}. Cap source: ${capSource}. Cap checked: ${capChecked}. Sampled: ${sampled}.`}</p>
    {warning ? <p className="mt-2 text-sm text-ink">{level === "unknown" || level === "stale"
      ? t`Ask the operator to refresh usage and verify the provider account allowance.`
      : t`Review the provider account and pending work. Export, migrate or upgrade before reaching the limit; retain immutable history.`}</p> : null}
  </section>;
}
export function dateLabel(value: string | null, kind: "date" | "timestamp" = "timestamp") {
  return value && Number.isFinite(Date.parse(value)) ? (kind === "date" ? formatDate(value) : formatDateTime(value)) : t`Unknown`;
}
