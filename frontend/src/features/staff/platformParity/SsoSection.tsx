import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { Trans } from "@lingui/react/macro";
import { CollapsibleSection, EmptyState, ErrorText, ListRow, Pagination, RelativeTime, StatusPill } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { ActionDialog } from "../platformSpaces/ActionDialog";
import { PAGE_SIZE } from "./parityRequest";
import { SsoProviderForm } from "./SsoProviderForm";
import { useOidcProviders, useUpdateOidcProvider, type OidcProvider } from "./ssoApi";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";
import { useStepBackPage } from "../../../lib/useStepBackPage";

function ToggleDialog({ provider, onClose }: { provider: OidcProvider; onClose: () => void }) {
  const update = useUpdateOidcProvider(provider.id);
  const turningOff = provider.is_enabled;
  return <ActionDialog title={turningOff ? t`Turn off this provider` : t`Turn on this provider`}
    confirmLabel={turningOff ? t`Turn off` : t`Turn on`} tone={turningOff ? "danger" : "default"}
    pending={update.isPending} error={update.error} onCancel={onClose}
    message={turningOff
      ? t`Nobody can sign in with ${ph({ providerDisplayName: provider.display_name })} until it is turned on again. Linked sign-ins are kept.`
      : t`People can sign in with ${ph({ providerDisplayName: provider.display_name })} again, including everyone already linked to it.`}
    onSubmit={() => update.mutate({ is_enabled: !turningOff },
      { onSuccess: () => { toast(turningOff ? t`Provider turned off.` : t`Provider turned on.`); onClose(); } })} />;
}

/** Removes a Clerk row's stored secret (write-only, so the console can only ever clear or replace it). */
function ClearSecretDialog({ provider, onClose }: { provider: OidcProvider; onClose: () => void }) {
  const update = useUpdateOidcProvider(provider.id);
  return <ActionDialog title={t`Clear the stored secret`} confirmLabel={t`Clear secret`} tone="danger"
    pending={update.isPending} error={update.error} onCancel={onClose}
    message={t`${ph({ providerDisplayName: provider.display_name })} will be treated as a public application until you add a new secret. The old secret cannot be shown again.`}
    onSubmit={() => update.mutate({ clear_client_secret: true },
      { onSuccess: () => { toast(t`Secret cleared.`); onClose(); } })} />;
}

/** OpenID Connect providers for the whole deployment. They can be turned off but never deleted. */
export function SsoSection() {
  const [page, setPage] = useState(1);
  const [adding, setAdding] = useState(false);
  const [toggling, setToggling] = useState<OidcProvider | null>(null);
  const [editing, setEditing] = useState<number | null>(null);
  const [clearing, setClearing] = useState<OidcProvider | null>(null);
  const list = useOidcProviders(page);
  useStepBackPage(list, page, setPage);
  const rows = list.data?.results ?? [];
  return <div className="grid gap-4">
    <p className="text-sm text-muted">
      {t`Providers cannot be deleted, because people's linked sign-ins depend on them. Turn one off instead.`}</p>
    <CollapsibleSection title={t`New provider`} open={adding} onToggle={() => setAdding(!adding)}><SsoProviderForm /></CollapsibleSection>
    {list.isLoading ? <LogoLoader size={48} className="min-h-24 py-3" />
      : list.isError ? <ErrorText resource={t`sign-on providers`} onRetry={isRetryable(list.error) ? () => { void list.refetch(); } : undefined} />
      : !rows.length ? <EmptyState message={t`No single sign-on providers yet.`} />
      : <div className="grid gap-3">{rows.map(provider => <div key={provider.id} className="grid gap-2"><ListRow title={provider.display_name}
        meta={<>{t`${ph({ providerSlug: provider.slug })} · ${ph({ issuer: provider.issuer })} · client ${ph({ clientId: provider.client_id })}`}
          {" · "}{provider.allow_auto_link ? t`links verified emails` : t`never links by email`}
          {" · "}<Trans>changed <RelativeTime date={provider.updated_at} inline exact /></Trans></>}
        right={<div className="flex flex-wrap items-center gap-2">
          <button type="button" className="desk-button" aria-expanded={editing === provider.id} aria-label={t`Edit ${ph({ providerDisplayName: provider.display_name })}`}
            onClick={() => setEditing(editing === provider.id ? null : provider.id)}>{t`Edit`}</button>
          <StatusPill label={provider.is_enabled ? t`On` : t`Off`} tone={provider.is_enabled ? "success" : "neutral"} />
          <button type="button" className={provider.is_enabled ? "desk-button-danger-outline" : "desk-button"}
            aria-label={provider.is_enabled ? t`Turn off ${ph({ providerDisplayName: provider.display_name })}` : t`Turn on ${ph({ providerDisplayName: provider.display_name })}`}
            onClick={() => setToggling(provider)}>{provider.is_enabled ? t`Turn off…` : t`Turn on…`}</button>
        </div>} />
        {editing === provider.id ? <SsoProviderForm key={provider.updated_at} row={provider} onDone={() => setEditing(null)} onClearSecret={() => setClearing(provider)} /> : null}
      </div>)}</div>}
    <Pagination page={page} totalPages={Math.max(1, Math.ceil((list.data?.count ?? 0) / PAGE_SIZE))} onChange={setPage}
      count={list.data?.count} pageSize={PAGE_SIZE} disabled={list.isFetching} />
    {toggling ? <ToggleDialog provider={toggling} onClose={() => setToggling(null)} /> : null}
    {clearing ? <ClearSecretDialog provider={clearing} onClose={() => setClearing(null)} /> : null}
  </div>;
}
