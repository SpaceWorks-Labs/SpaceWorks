import { LogoLoader } from "../../../components/LogoLoader";
import { t } from "@lingui/core/macro";
import { StructuredApiError } from "../../../lib/api";
import type { AnalyticsScope } from "./analyticsApi";
import { useWebTelemetry, type WebTelemetryConfig } from "./telemetryApi";
import { TelemetryDetails } from "./TelemetryDetails";
import { TelemetryProviderHelp } from "./TelemetryProviderHelp";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { hasBlankNumber } from "../../../components/ui/NumberInput";
import { useBlankNumberCheck } from "../../../components/ui/BlankNumberCheck";
import { useServerDraft } from "../../../lib/useServerDraft";

export function WebTelemetrySettings({ scope }: { scope: AnalyticsScope }) {
  const { query, save } = useWebTelemetry(scope); const blank = useBlankNumberCheck();
  const { value: draft, set: setDraft, saved } = useServerDraft<WebTelemetryConfig | null>(query.data?.config ?? null);
  if (query.isPending) return <LogoLoader label={t`Loading web telemetry settings…`} />;
  if (query.error || !draft) return <p role="alert">{t`Web telemetry settings could not load.`}</p>;
  const providers: Record<string, string> = {
    none: t`None`, plausible: t`Plausible`, umami: t`Umami`, ga4: t`Google Analytics 4`,
    firebase: t`Firebase`, posthog: t`PostHog`, clarity: t`Microsoft Clarity`,
  };
  const page = (patch: Partial<WebTelemetryConfig["pageview"]>) => setDraft({ ...draft, pageview: { ...draft.pageview, ...patch } });
  const replay = (patch: Partial<WebTelemetryConfig["replay"]>) => setDraft({ ...draft, replay: { ...draft.replay, ...patch } });
  return <section className="grid gap-3 rounded-xl border border-line p-4" aria-labelledby="telemetry-title">
    <h2 id="telemetry-title" className="title-section">{t`Web telemetry`}</h2>
    <p>{t`Collection starts only after a visitor consents. Project identifiers are public.`}</p>
    <label>{t`Page analytics`}<select value={draft.pageview.provider} onChange={e => page({ provider: e.target.value as WebTelemetryConfig["pageview"]["provider"], ...(e.target.value === "firebase" ? { site_id: "" } : {}) })}>
      {["none", "plausible", "umami", "ga4", "firebase", "posthog"].map(x => <option key={x} value={x}>{providers[x]}</option>)}
    </select></label>
    <TelemetryProviderHelp provider={draft.pageview.provider} />
    {draft.pageview.provider !== "firebase" ? <label>{t`Site or measurement ID`}<input value={draft.pageview.site_id} onChange={e => page({ site_id: e.target.value })} /></label> : <p>{t`Enter the Firebase Analytics G- measurement ID in Firebase web configuration below.`}</p>}
    <label>{t`Approved endpoint`}<input type="url" value={draft.pageview.endpoint} onChange={e => page({ endpoint: e.target.value })} /></label>
    <label>{t`Session replay`}<select value={draft.replay.provider} onChange={e => replay({ provider: e.target.value as WebTelemetryConfig["replay"]["provider"] })}>
      {["none", "clarity", "posthog"].map(x => <option key={x} value={x}>{providers[x]}</option>)}
    </select></label>
    <TelemetryProviderHelp provider={draft.replay.provider} />
    <p>{t`PostHog replay covers anonymous public home, inventory, events, shop and booking browse pages and About. Clarity replay is limited to anonymous About visits. Private pages and detail pages stay excluded.`}</p>
    <label>{t`Replay project ID`}<input value={draft.replay.site_id} onChange={e => replay({ site_id: e.target.value })} /></label>
    <label>{t`Replay endpoint`}<input type="url" value={draft.replay.endpoint} onChange={e => replay({ endpoint: e.target.value })} /></label>
    <TelemetryDetails value={draft} onChange={setDraft} />
    <button type="button" disabled={save.isPending} aria-describedby={blank.describedBy}
      onClick={event => { if (blank.ready(hasBlankNumber(draft), event)) save.mutate(draft, { onSuccess: () => saved(draft) }); }}>{t`Save web telemetry`}</button>
    {blank.note}
    {save.error ? <p role="alert">{save.error instanceof StructuredApiError ? save.error.message : t`Could not save web telemetry settings.`}</p> : null}
    {save.isSuccess ? <LiveStatus>{t`Web telemetry settings saved.`}</LiveStatus> : null}
  </section>;
}



