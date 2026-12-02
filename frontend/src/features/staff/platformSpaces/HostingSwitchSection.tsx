import { t } from "@lingui/core/macro";
import { ErrorText, StatusPill } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { actionErrorText } from "./ActionDialog";
import { useHostingSwitch, useSetHostingSwitch } from "./limitsApi";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";

export const HOSTING_DOCS_URL = "https://github.com/SpaceWorks-Labs/SpaceWorks/blob/main/docs/self-hosting.md#plans-and-hosting-other-makerspaces-optional";

/** The one on/off switch for plans, limits, hosting requests and the platform fallbacks (default off). */
export function HostingSwitchSection() {
  const state = useHostingSwitch();
  const save = useSetHostingSwitch();
  if (state.isLoading) return <LogoLoader size={48} className="min-h-16 py-3" />;
  if (state.isError || !state.data) return <ErrorText resource={t`the hosting switch`} onRetry={isRetryable(state.error) ? () => { void state.refetch(); } : undefined} />;
  const { enabled, forced_by_environment: forced, applications_open: open, applications_forced_by_environment: openForced } = state.data;
  return <div className="grid gap-3">
    <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
      <input type="checkbox" checked={Boolean(enabled)} disabled={forced || save.isPending}
        onChange={event => save.mutate(event.target.checked, { onSuccess: () => toast(t`Hosting switch saved.`) })} />
      {t`Host other makerspaces on this install`}
      <StatusPill label={enabled ? t`On` : t`Off`} tone={enabled ? "success" : "neutral"} />
    </label>
    <p className="text-sm text-muted">{t`Lets this install host other makerspaces: plans and limits per space, host-your-makerspace requests, subdomains and shared credentials. Off by default; nothing changes for your own spaces while it's off.`}</p>
    {forced ? <p className="text-sm text-muted">{t`Set by the server (MANAGED_PLANS_ENABLED). Remove that setting to control it here.`}</p> : null}
    {enabled && open !== undefined ? <div className="grid gap-1">
      <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
        <input type="checkbox" checked={Boolean(open)} disabled={openForced || save.isPending}
          onChange={event => save.mutate({ applications_open: event.target.checked }, { onSuccess: () => toast(t`Hosting switch saved.`) })} />
        {t`Accept new hosting requests`}
        <StatusPill label={open ? t`Open` : t`Closed`} tone={open ? "success" : "neutral"} />
      </label>
      <p className="text-sm text-muted">{t`Closed: the public request form refuses new requests. Requests already sent keep going through review.`}</p>
      {openForced ? <p className="text-sm text-muted">{t`Set by the server (HOSTING_APPLICATIONS_OPEN). Remove that setting to control it here.`}</p> : null}
    </div> : null}
    <a className="desk-link inline-flex min-h-11 w-fit items-center" href={HOSTING_DOCS_URL} target="_blank" rel="noreferrer">{t`How hosting other makerspaces works ↗`}</a>
    {save.error ? <p role="alert" className="text-sm text-danger">{actionErrorText(save.error)}</p> : null}
  </div>;
}
