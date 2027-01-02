import { Trans } from "@lingui/react/macro";
import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { DetailLayout } from "../../components/layouts";
import { QueryContent } from "../../components/layouts/LayoutFrame";
import { reviewStatusLabel } from "./lifecycleLabels";
import { Callout, ConfirmDialog, EmptyState, ErrorBlock, ListRow, OverflowMenu, RelativeTime, StatusPill } from "../../components/ui";
import { WholeSpaceFieldset } from "./units/unitLimit";
import { ApiClientScopePicker } from "./ApiClientScopePicker";
import {
  scopeOptionsForClient,
  type ApiClient,
  type ApiClientScopeOption,
  type ApiKeyRequest,
} from "./apiClientsApi";
import { isRetryable } from "../../lib/api/errors";
type Props = {
  makerspaceId?: number;
  canManageMakerspace: boolean;
  clients: ApiClient[] | undefined;
  clientsLoading: boolean;
  clientsError: Error | null;
  onRetry?: () => void;
  requests: ApiKeyRequest[] | undefined;
  requestsLoading?: boolean;
  requestsError?: Error | null;
  deletePending: boolean;
  deleteError: Error | null;
  rotatePending: boolean;
  rotateError: Error | null;
  activePending?: boolean;
  activeError?: Error | null;
  onSetActive?: (clientId: number, active: boolean) => void;
  scopeOptions: ApiClientScopeOption[];
  scopesLoading: boolean;
  scopesError: Error | null;
  onRetryScopes?: () => void;
  scopeUpdatePending: boolean;
  scopeUpdateError: Error | null;
  onDelete: (clientId: number) => void;
  onRotate: (clientId: number) => void;
  onScopesUpdate: (clientId: number, scopes: string[]) => void;
};

export function ApiClientListCard({
  makerspaceId,
  canManageMakerspace,
  clients,
  clientsLoading,
  clientsError,
  onRetry,
  requests,
  requestsLoading,
  requestsError,
  deletePending,
  deleteError,
  rotatePending,
  rotateError,
  activePending = false,
  activeError = null,
  onSetActive,
  scopeOptions,
  scopesLoading,
  scopesError,
  onRetryScopes,
  scopeUpdatePending,
  scopeUpdateError,
  onDelete,
  onRotate,
  onScopesUpdate,
}: Props) {
  const errors = [scopesError, scopeUpdateError, deleteError, rotateError, activeError].filter(Boolean);
  return <div className="grid gap-3">
    {canManageMakerspace ? <>
      <QueryContent state={{ status: clientsLoading ? "loading" : clientsError ? "error" : "ready", error: isRetryable(clientsError) ? t`Couldn't load API clients. Try again.` : clientsError?.message, onRetry }}>
      <WholeRows makerspaceId={makerspaceId}>{clients?.map(client => <ApiClientRow key={client.id} client={client} scopeOptions={scopeOptions}
        scopesLoading={scopesLoading} updatePending={scopeUpdatePending} deletePending={deletePending}
        rotatePending={rotatePending} activePending={activePending} onSetActive={onSetActive} updateError={scopeUpdateError} scopesError={scopesError} onRetryScopes={onRetryScopes} onDelete={onDelete} onRotate={onRotate} onScopesUpdate={onScopesUpdate} />)}</WholeRows>
      {!clientsLoading && clients?.length === 0 ? <EmptyState message={t`No clients yet. The secret appears once, right after you create one.`} /> : null}
      </QueryContent>
      {errors.map((error, index) => <ErrorBlock key={index} error={error!} />)}
    </> : <>
      <QueryContent state={{ status: requestsLoading ? "loading" : requestsError ? "error" : "ready", error: isRetryable(requestsError) ? t`Couldn't load API access requests. Try again.` : requestsError?.message, onRetry }}>
      {requests?.map(request => <ListRow key={request.id} title={request.label}
        meta={<><RelativeTime date={request.created_at} />{request.resolution_note ? ` · ${request.resolution_note}` : ""}</>}
        right={<StatusPill label={reviewStatusLabel(request.status)} />} />)}
      {requests?.length === 0 ? <EmptyState message={t`No API access requests yet. Send a request to connect your tools.`} /> : null}
      </QueryContent>
    </>}
  </div>;
}

/** Clients serve the whole space, so a role limited to one unit reads them and changes none (decision 2301). */
function WholeRows({ makerspaceId, children }: { makerspaceId?: number; children: ReactNode }) {
  return makerspaceId === undefined ? <>{children}</> : <WholeSpaceFieldset makerspaceId={makerspaceId}>{children}</WholeSpaceFieldset>;
}

const confirmCopy = () => ({
  rotate: { title: t`Rotate client secret?`, message: t`The current secret keeps working for 24 hours. Copy the replacement after rotating.`, label: t`Rotate secret` },
  revoke: { title: t`Revoke API client?`, message: t`Tools using this client stop working at once. You can reactivate it later.`, label: t`Revoke` },
  delete: { title: t`Delete API client?`, message: t`Tools using this client lose access, and the client is gone for good.`, label: t`Delete` },
});

function ApiClientRow({ client, scopeOptions, scopesLoading, updatePending, updateError, scopesError, onRetryScopes, deletePending, rotatePending, activePending, onSetActive, onDelete, onRotate, onScopesUpdate }: {
  client: ApiClient;
  scopeOptions: ApiClientScopeOption[];
  scopesLoading: boolean;
  updatePending: boolean;
  updateError: Error | null;
  scopesError: Error | null;
  onRetryScopes?: () => void;
  deletePending: boolean;
  rotatePending: boolean;
  activePending: boolean;
  onSetActive?: (clientId: number, active: boolean) => void;
  onDelete: (clientId: number) => void;
  onRotate: (clientId: number) => void;
  onScopesUpdate: (clientId: number, scopes: string[]) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [confirm, setConfirm] = useState<"rotate" | "delete" | "revoke" | null>(null);
  const [selected, setSelected] = useState<string[]>(client.scopes);
  useEffect(() => setSelected(client.scopes), [client.scopes]);
  const clientScopeOptions = useMemo(
    () => scopeOptionsForClient(scopeOptions, client.client_type),
    [client.client_type, scopeOptions],
  );
  const grantable = useMemo(
    () => selected.filter((scope) => clientScopeOptions.some(
      (option) => option.value === scope && option.grantable,
    )),
    [clientScopeOptions, selected],
  );
  const hasLegacy = client.scopes.includes("legacy:v1");
  const changed = grantable.join("\0") !== client.scopes.join("\0");
  return <>
    <ListRow title={client.label} identity={{ kind: "icon", icon: "Settings", tone: "accent" }}
      meta={<span className="grid gap-1"><span className="break-all tabular-nums">{client.client_id}</span>
        <span>{client.allowed_origins.length ? client.allowed_origins.join(", ") : t`No browser origins configured.`}</span>
        <span><Trans>Created <RelativeTime date={client.created_at} inline /></Trans> · {client.last_seen_at ? <><Trans>Last used <RelativeTime date={client.last_seen_at} inline /></Trans></> : t`Never used`}</span></span>}
      right={<div className="flex flex-wrap items-center gap-2"><StatusPill label={client.is_active ? t`Active` : t`Inactive`} tone={client.is_active ? "success" : "neutral"} />
        {client.client_type === "peer" ? <StatusPill label={t`Another space`} /> : null}
        <StatusPill label={plural(ph({ scopesCount: client.scopes.length }), { one: "# scope", other: "# scopes" })} />
        {hasLegacy ? <StatusPill label={t`Legacy v1`} tone="warn" /> : null}
        <button className="desk-button" onClick={() => setEditing(true)}>{t`Edit scopes`}</button>
        <OverflowMenu label={t`Actions for ${ph({ clientLabel: client.label })}`} actions={[
          { label: t`Rotate secret`, onClick: () => setConfirm("rotate"), disabled: rotatePending, confirms: true },
          ...(onSetActive ? [client.is_active
            ? { label: t`Revoke`, onClick: () => setConfirm("revoke"), disabled: activePending, tone: "danger" as const, confirms: true }
            : { label: t`Reactivate`, onClick: () => onSetActive(client.id, true), disabled: activePending }] : []),
          { label: t`Delete`, onClick: () => setConfirm("delete"), disabled: deletePending, tone: "danger", confirms: true },
        ]} /></div>} />
    {editing ? <DetailLayout presentation="drawer" open onClose={() => { setSelected(client.scopes); setEditing(false); }} title={t`Scopes for ${ph({ clientLabel: client.label })}`}
      state={{ status: scopesLoading ? "loading" : scopesError ? "error" : "ready", error: isRetryable(scopesError) ? t`Couldn't load API scopes. Try again.` : scopesError?.message, onRetry: onRetryScopes }}
      footer={{ secondary: [{ label: t`Discard`, onClick: () => { setSelected(client.scopes); setEditing(false); } }],
        primary: { label: t`Save scopes`, pending: updatePending, disabled: !grantable.length || !changed,
          onClick: () => onScopesUpdate(client.id, grantable) } }}
      main={<div className="grid gap-4">{hasLegacy ? <Callout size="card" tone="warn" lead={t`Legacy v1 access`} body={t`Select explicit replacement scopes and save. Viewing this client never changes its access.`} /> : null}
        <ApiClientScopePicker options={clientScopeOptions} selected={selected} onChange={setSelected} disabled={updatePending} />
        {updateError || scopesError ? <ErrorBlock error={(updateError ?? scopesError)!} /> : null}</div>} /> : null}
    <ConfirmDialog open={confirm !== null} title={confirmCopy()[confirm ?? "rotate"].title}
      message={confirmCopy()[confirm ?? "rotate"].message}
      confirmLabel={confirmCopy()[confirm ?? "rotate"].label} tone={confirm === "rotate" ? "default" : "danger"}
      pending={deletePending || rotatePending || activePending} onCancel={() => setConfirm(null)}
      onConfirm={() => {
        if (confirm === "delete") onDelete(client.id);
        else if (confirm === "revoke") onSetActive?.(client.id, false);
        else onRotate(client.id);
        setConfirm(null);
      }} />
  </>;
}
