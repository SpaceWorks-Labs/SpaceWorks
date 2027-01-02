import { ph, t } from "@lingui/core/macro";
import { useId, useRef, useState } from "react";

import { ErrorBlock, ErrorText, SettingsRow } from "../../components/ui";
import { DomainSettingsFields } from "./DomainSettingsFields";
import { SettingLock } from "./SettingLock";
import { AreaPricingSection } from "./areaPayments/AreaPricingSection";
import { useEffectiveAuthority } from "./settingsAuthorityApi";
import {
  DOMAIN_TITLES,
  type DomainSettingValues,
  type SettingsDomain,
  useDomainSettings,
  useUpdateDomainSettings,
} from "./domainSettingsApi";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable, placeFieldErrors, StructuredApiError } from "../../lib/api/errors";
import { wireFieldErrors } from "./fieldErrorWiring";
import { LiveStatus } from "../../components/ui/LiveStatus";

type Props = { makerspaceId: number; domain: SettingsDomain };

const readOnlyNote = (): Record<SettingsDomain, string> => ({
  shop: t`Shop Managers can change shop settings unless the Space Manager locks them.`,
  events: t`You can see these settings. The Space Manager decides who can change them.`,
  bookings: t`You can see these settings. The Space Manager decides who can change them.`,
  machines: t`You can see these settings. Changing them needs the Space Manager's go-ahead, and your machine types must cover every machine here, because they apply to all of them.`,
  inventory: t`You can change loan length and renewals. The Space Manager decides who can change the rest.`,
});

/**
 * One domain's feature switches and settings, saved through the domain-settings endpoint so
 * the domain's own manager can change them without holding manage_makerspace.
 */
export function DomainSettingsSection({ makerspaceId, domain }: Props) {
  return <DomainSettingsEditor key={`${makerspaceId}-${domain}`} makerspaceId={makerspaceId} domain={domain} />;
}

function domainFieldErrors(error: unknown, group: "features" | "settings", shown: string[]) {
  if (error instanceof StructuredApiError && error.status === 400) {
    const { [group]: nested, ...other } = error.body;
    if (nested && typeof nested === "object" && !Array.isArray(nested)) {
      return placeFieldErrors(new StructuredApiError(error.status, { ...other, ...nested }), shown);
    }
  }
  return placeFieldErrors(error, shown);
}

function canRetryWrite(error: unknown) {
  return Boolean(error) && isRetryable(error) && !(error instanceof StructuredApiError && error.status === 429);
}

function DomainSettingsEditor({ makerspaceId, domain }: Props) {
  const query = useDomainSettings(makerspaceId, domain);
  const authority = useEffectiveAuthority(makerspaceId);
  // Separate mutations so a failed toggle and a failed settings save report in their own place.
  const toggle = useUpdateDomainSettings(makerspaceId, domain);
  const save = useUpdateDomainSettings(makerspaceId, domain);
  const pendingWrite = useRef(false);
  const fieldIds = useId();
  if (query.isLoading) return <LogoLoader label={t`Loading settings…`} size={48} className="min-h-16 py-3" />;
  if (!query.data) {
    return <ErrorBlock error={query.error ?? new Error(t`Couldn't load these settings.`)}
      onRetry={isRetryable(query.error) ? () => { void query.refetch(); } : undefined} />;
  }
  const { editable, features, settings } = query.data;
  const permissions = query.data.setting_permissions ?? {};
  const busy = toggle.isPending || save.isPending;
  // Only the Space Manager manages locks; everyone else sees which settings are locked.
  const canLock = authority.data?.modules?.some(row => row.module === domain && row.space_manager) ?? false;
  const lockedFields = new Set(Object.entries(permissions).filter(([, value]) => !value.editable).map(([key]) => key));
  const canToggle = (changes: Record<string, boolean>) => Object.entries(changes).every(([key, enabled]) =>
    features.some(feature => feature.key === key && feature.editable && (feature.available || (feature.enabled && !enabled))));
  const settingNames = Object.keys(settings);
  const canSave = (changes: DomainSettingValues) => Object.keys(changes).every(
    field => settingNames.includes(field) && !lockedFields.has(field));
  const runWrite = (start: (done: () => void) => void) => {
    // A second change can arrive before React renders the pending state.
    if (busy || pendingWrite.current) return;
    pendingWrite.current = true;
    start(() => { pendingWrite.current = false; });
  };
  const writeFeatures = (changes: Record<string, boolean>) => {
    if (canToggle(changes)) runWrite(done => toggle.mutate({ features: changes }, { onSettled: done }));
  };
  const writeSettings = (changes: DomainSettingValues) => {
    if (canSave(changes)) runWrite(done => save.mutate({ settings: changes }, { onSettled: done }));
  };
  const failedFeatures = toggle.variables?.features;
  const failedSettings = save.variables?.settings;
  const featureErrors = domainFieldErrors(toggle.error, "features", features.map(feature => feature.key));
  const settingErrors = domainFieldErrors(save.error, "settings", settingNames);
  const featureWire = wireFieldErrors(featureErrors.on, fieldIds);
  return <div className="grid min-w-0 gap-2">
    {!editable ? <p role="note" className="text-sm text-muted">{readOnlyNote()[domain]}</p> : null}
    {features.length ? <SettingsRow label={t`Features`}
      helper={t`Optional features for this area. Each has its own switch; turning one off keeps its data.`}>
      <fieldset className="grid min-w-0 gap-2">
        <legend className="sr-only">{t`${ph({ area: DOMAIN_TITLES[domain] })} features`}</legend>
        {features.map((feature) => {
          const field = featureWire(feature.key);
          return <div key={feature.key} className="grid min-w-0 gap-1">
            <label className="min-h-11 flex items-start gap-3 text-sm text-ink">
              <input className="mt-1 h-4 w-4" type="checkbox" checked={feature.enabled}
                // An enabled switch whose module went away can still be turned off.
                disabled={!feature.editable || busy || (!feature.available && !feature.enabled)}
                {...field.control} onChange={(event) => writeFeatures({ [feature.key]: event.target.checked })} />
              <span className="grid min-w-0 gap-0.5">
                <span>{feature.label}</span>
                {feature.description ? <span className="text-muted">{feature.description}</span> : null}
                {!feature.available ? <span className="text-muted">{t`Needs a module that is not installed here.`}</span> : null}
              </span>
            </label>
            {field.message}
            <SettingLock makerspaceId={makerspaceId} settingKey={feature.key} label={feature.label}
              locked={feature.locked} canLock={canLock} />
          </div>;
        })}
        <ErrorText message={featureErrors.general}
          onRetry={!busy && failedFeatures && canRetryWrite(toggle.error) && canToggle(failedFeatures)
            ? () => writeFeatures(failedFeatures) : undefined} />
        {toggle.isSuccess ? <LiveStatus className="text-sm text-muted">{t`Features updated.`}</LiveStatus> : null}
      </fieldset>
    </SettingsRow> : null}
    {settingNames.length ? <DomainSettingsFields key={JSON.stringify(settings)} values={settings}
      disabled={busy || settingNames.every(field => lockedFields.has(field))}
      lockedFields={lockedFields}
      renderLock={(field, label) => <SettingLock makerspaceId={makerspaceId} settingKey={field} label={label}
        locked={permissions[field]?.locked ?? false} canLock={canLock} />}
      pending={save.isPending} error={settingErrors.general} errorOn={settingErrors.on}
      onRetry={!busy && failedSettings && canRetryWrite(save.error) && canSave(failedSettings)
        ? () => writeSettings(failedSettings) : undefined}
      onSave={writeSettings} /> : null}
    {save.isSuccess ? <LiveStatus className="text-sm text-muted">{t`Settings saved.`}</LiveStatus> : null}
  </div>;
}

/** Collapsible inline variant for consoles that list their settings on the page (Machines). */
export function DomainSettingsDisclosure({ makerspaceId, domain }: Props) {
  const [open, setOpen] = useState(false);
  return <details className="mb-4 overflow-hidden rounded-xl border border-line bg-panel"
    onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary className="min-h-11 cursor-pointer bg-surface px-4 py-3 text-sm font-semibold text-ink">{DOMAIN_TITLES[domain]}</summary>
    {/* Mounted only while open, so the console does not fetch settings nobody asked to see. */}
    {open ? <div className="grid gap-2 p-3"><DomainSettingsSection makerspaceId={makerspaceId} domain={domain} />
      <AreaPricingSection makerspaceId={makerspaceId} domain={domain} /></div> : null}
  </details>;
}
