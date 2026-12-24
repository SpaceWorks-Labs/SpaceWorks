import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ApiClientCreateCard } from "./ApiClientCreateCard";
import { ApiClientListCard } from "./ApiClientListCard";
import {
  apiClientsQueryKey,
  apiClientScopesQueryKey,
  apiKeyRequestsQueryKey,
  apiSettingsQueryKey,
  createApiClient,
  deleteApiClient,
  requestApiKey,
  rotateApiClient,
  scopeOptionsForClient,
  setApiClientActive,
  splitOrigins,
  type ApiClient,
  type ApiClientCreateResponse,
  type ApiClientType,
  type ApiKeyRequest,
  type ApiSettings,
  type ApiClientScopeCatalog,
  updateApiClientScopes,
} from "./apiClientsApi";
import { ApiClientsAccessSummary } from "./ApiClientsAccessSummary";
import { SettingsLayout } from "../../components/layouts";
import { Modal, PagePager } from "../../components/ui";
import { ApiClientSecretReveal } from "./ApiClientSecretReveal";
import { UnitLimitNote, useUnitLimited } from "./units/unitLimit";
import { OAuthAppsSection } from "./OAuthAppsSection";
import { type Makerspace, useStaffGet } from "./StaffPanels";
import { isRetryable } from "../../lib/api/errors";
import { useStepBackPage } from "../../lib/useStepBackPage";

type ApiPage<T> = { count?: number; next?: string | null; results: T[] };
const pagedKey = (key: readonly unknown[], page: number) => page > 1 ? [...key, page] : [...key];

export function ApiClientsPanel({
  makerspace,
  isSuperadmin,
  canManageMakerspace,
}: {
  makerspace: Makerspace;
  isSuperadmin: boolean;
  canManageMakerspace: boolean;
}) {
  const queryClient = useQueryClient();
  const limited = useUnitLimited(makerspace.id, canManageMakerspace);
  const [label, setLabel] = useState("");
  const [reason, setReason] = useState("");
  const [origins, setOrigins] = useState("");
  const [scopes, setScopes] = useState<string[]>([]);
  const [clientType, setClientType] = useState<ApiClientType>("server");
  const [submitted, setSubmitted] = useState(false);
  const [oneTimeSecret, setOneTimeSecret] = useState<ApiClientCreateResponse | null>(null);
  // A rotated secret opens over the list, next to the action, rather than in the create
  // section above it where a show-once secret could appear off-screen.
  const [rotatedSecret, setRotatedSecret] = useState<ApiClientCreateResponse | null>(null);
  // screens-01a F5: both lists are paginated; a client past the first page must still be rotated or revoked.
  const [requestPage, setRequestPage] = useState(1);
  const [clientPage, setClientPage] = useState(1);
  const requests = useStaffGet<ApiPage<ApiKeyRequest>>(
    pagedKey(apiKeyRequestsQueryKey(makerspace.id), requestPage),
    `/admin/api-key-requests?makerspace=${makerspace.id}${requestPage > 1 ? `&page=${requestPage}` : ""}`,
    !canManageMakerspace,
  );
  const apiClients = useStaffGet<ApiPage<ApiClient>>(
    pagedKey(apiClientsQueryKey(makerspace.id), clientPage),
    `/admin/makerspace/${makerspace.id}/api-clients${clientPage > 1 ? `?page=${clientPage}` : ""}`,
    canManageMakerspace,
  );
  const leavingRequests = useStepBackPage(requests, requestPage, setRequestPage);
  const leavingClients = useStepBackPage(apiClients, clientPage, setClientPage);
  const scopeOptions = useStaffGet<ApiClientScopeCatalog>(
    apiClientScopesQueryKey(makerspace.id),
    `/admin/makerspace/${makerspace.id}/api-client-scopes`,
    canManageMakerspace,
  );
  const settings = useStaffGet<ApiSettings>(
    apiSettingsQueryKey(makerspace.id),
    `/admin/makerspace/${makerspace.id}/api-settings`,
    isSuperadmin,
  );
  const catalog = scopeOptions.data?.results ?? [];
  const createCatalog = scopeOptionsForClient(catalog, clientType);
  const selectableCreateScopes = scopes.filter((scope) => (
    createCatalog.some((option) => option.value === scope && option.grantable)
  ));
  const requestKey = useMutation({
    mutationFn: () => requestApiKey(makerspace.id, label, reason, splitOrigins(origins)),
    onSuccess: () => {
      setLabel("");
      setReason("");
      setOrigins("");
      setSubmitted(true);
      queryClient.invalidateQueries({ queryKey: apiKeyRequestsQueryKey(makerspace.id) });
    },
  });
  const createClient = useMutation({
    mutationFn: () => createApiClient(
      makerspace.id,
      label,
      splitOrigins(origins),
      selectableCreateScopes,
      clientType,
    ),
    onSuccess: (created) => {
      setLabel("");
      setOrigins("");
      setScopes([]);
      setClientType("server");
      setOneTimeSecret(created);
      queryClient.invalidateQueries({ queryKey: apiClientsQueryKey(makerspace.id) });
    },
  });
  const deleteClient = useMutation({
    mutationFn: deleteApiClient,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: apiClientsQueryKey(makerspace.id) });
    },
  });
  const rotateClient = useMutation({
    mutationFn: rotateApiClient,
    onSuccess: (rotated) => {
      setRotatedSecret(rotated);
      queryClient.invalidateQueries({ queryKey: apiClientsQueryKey(makerspace.id) });
    },
  });
  const setActive = useMutation({
    mutationFn: ({ clientId, active }: { clientId: number; active: boolean }) => setApiClientActive(clientId, active),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: apiClientsQueryKey(makerspace.id) });
    },
  });
  const updateScopes = useMutation({
    mutationFn: ({ clientId, nextScopes }: { clientId: number; nextScopes: string[] }) => (
      updateApiClientScopes(clientId, nextScopes)
    ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: apiClientsQueryKey(makerspace.id) });
    },
  });
  const handleLabelChange = (value: string) => {
    setLabel(value);
    if (!canManageMakerspace) setSubmitted(false);
  };
  const handleReasonChange = (value: string) => {
    setReason(value);
    setSubmitted(false);
  };
  const handleOriginsChange = (value: string) => {
    setOrigins(value);
    if (!canManageMakerspace) setSubmitted(false);
  };
  return (<>
    <Modal open={Boolean(rotatedSecret)} onClose={() => setRotatedSecret(null)} title={t`New client secret`}>
      {rotatedSecret ? <ApiClientSecretReveal secret={rotatedSecret.client_secret} onDismiss={() => setRotatedSecret(null)} /> : null}
    </Modal>
    <SettingsLayout header={{ title: t`API access`, subtitle: t`Let your own tools work with ${ph({ makerspaceName: makerspace.name })}, without sharing anyone’s login.` }}
      state={{ status: "ready" }} sections={[{ id: "new-client", title: canManageMakerspace ? t`New API client` : t`Request API access`, rows: (<>
          {limited ? <UnitLimitNote /> : <ApiClientCreateCard
            canManageMakerspace={canManageMakerspace}
            label={label}
            reason={reason}
            origins={origins}
            submitted={submitted}
            oneTimeSecret={oneTimeSecret}
            isPending={canManageMakerspace ? createClient.isPending : requestKey.isPending}
            error={canManageMakerspace ? createClient.error : requestKey.error}
            scopeOptions={createCatalog}
            scopes={selectableCreateScopes}
            clientType={clientType}
            onClientTypeChange={(next) => { setClientType(next); setScopes([]); }}
            scopesLoading={scopeOptions.isLoading}
            scopesError={scopeOptions.error}
            onRetryScopes={isRetryable(scopeOptions.error) ? () => { void scopeOptions.refetch(); } : undefined}
            onLabelChange={handleLabelChange}
            onReasonChange={handleReasonChange}
            onOriginsChange={handleOriginsChange}
            onScopesChange={setScopes}
            onSubmit={() => canManageMakerspace ? createClient.mutate() : requestKey.mutate()}
            onDismissSecret={() => setOneTimeSecret(null)}
          />}
          </>) }, { id: "clients", title: canManageMakerspace ? t`Clients` : t`Your requests`, rows: (<>
          <ApiClientListCard
            makerspaceId={canManageMakerspace ? makerspace.id : undefined}
            canManageMakerspace={canManageMakerspace}
            clients={apiClients.data?.results}
            clientsLoading={apiClients.isLoading || leavingClients}
            clientsError={leavingClients ? null : apiClients.error}
            onRetry={[apiClients.error, requests.error].filter(Boolean).some(isRetryable) ? () => { void (canManageMakerspace ? apiClients.refetch() : requests.refetch()); } : undefined}
            requests={requests.data?.results}
            requestsLoading={requests.isLoading || leavingRequests}
            requestsError={leavingRequests ? null : requests.error}
            deletePending={deleteClient.isPending}
            deleteError={deleteClient.error}
            rotatePending={rotateClient.isPending}
            rotateError={rotateClient.error}
            scopeOptions={catalog}
            scopesLoading={scopeOptions.isLoading}
            scopesError={scopeOptions.error}
            onRetryScopes={isRetryable(scopeOptions.error) ? () => { void scopeOptions.refetch(); } : undefined}
            scopeUpdatePending={updateScopes.isPending}
            scopeUpdateError={updateScopes.error}
            activePending={setActive.isPending}
            activeError={setActive.error}
            onSetActive={(clientId, active) => setActive.mutate({ clientId, active })}
            onDelete={(clientId) => deleteClient.mutate(clientId)}
            onRotate={(clientId) => {
              const client = apiClients.data?.results.find((row) => row.id === clientId);
              if (client) rotateClient.mutate(client);
            }}
            onScopesUpdate={(clientId, nextScopes) => updateScopes.mutate({ clientId, nextScopes })}
          />
          {canManageMakerspace
            ? <PagePager page={clientPage} setPage={setClientPage} count={apiClients.data?.count} next={apiClients.data?.next} disabled={apiClients.isFetching} />
            : <PagePager page={requestPage} setPage={setRequestPage} count={requests.data?.count} next={requests.data?.next} disabled={requests.isFetching} />}
          </>) }, ...(canManageMakerspace ? [{ id: "oauth-apps", title: t`App connections (OAuth)`,
            rows: <OAuthAppsSection makerspaceId={makerspace.id} /> }] : []), { id: "developer-reference", title: t`Developer reference`, rows: <ApiClientsAccessSummary makerspace={makerspace} isSuperadmin={isSuperadmin} settings={settings.data} loading={isSuperadmin && settings.isLoading} error={isSuperadmin ? settings.error : null} onRetry={isRetryable(settings.error) ? () => { void settings.refetch(); } : undefined} /> }]} />
  </>);
}
