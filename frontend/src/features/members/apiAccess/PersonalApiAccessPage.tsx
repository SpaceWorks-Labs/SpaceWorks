import { QueryErrors } from "../../../components/ui/QueryErrors";
// /account/api-access (#196): my personal access tokens and the apps I connected.
// Creating a token asks for a fresh sign-in check (the API client prompts for it).
import { ph, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { SettingsLayout } from "../../../components/layouts";
import { ConfirmDialog, EmptyState, ErrorBlock, ErrorText, Field, ListRow, RelativeTime, StatusPill } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { MemberAuthPanel } from "../MemberAuthPanel";
import { ApiClientSecretReveal } from "../../staff/ApiClientSecretReveal";
import {
  accessTokensKey, connectedAppsKey, createAccessToken, disconnectApp, getPersonScopes, listAccessTokens,
  listConnectedApps, personScopesKey, revokeAccessToken,
} from "./personalApiAccessApi";
import { BoxArt } from "../../../components/BoxSpinner";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { useUnsavedForm, useUnsavedWork } from "../../../lib/unsavedWork";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { boxText, readTypedNumber } from "../../../lib/typedNumber";

export function PersonalApiAccessPage() {
  const queryClient = useQueryClient();
  const tokens = useQuery({ queryKey: accessTokensKey, queryFn: listAccessTokens, retry: false });
  const apps = useQuery({ queryKey: connectedAppsKey, queryFn: listConnectedApps, retry: false });
  const catalog = useQuery({ queryKey: personScopesKey, queryFn: getPersonScopes, retry: false });
  const [name, setName] = useState("");
  useUnsavedWork(name !== "");
  const [scopes, setScopes] = useState<string[]>([]);
  const [space, setSpace] = useState<string>("");
  const [days, setDays] = useState("90");
  const daysSent = useUnsavedForm(days);
  // line-web-04b-r5: an emptied or unreadable expiry is named at the box and blocks the token; it never becomes 90 days.
  const typedDays = parseIntegerDraft(days, 1, 365);
  const expiresInDays = typedDays.value;
  const validDays = expiresInDays !== null;
  const [secret, setSecret] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<{ kind: "token" | "app"; id: number; name: string } | null>(null);
  const creating = useRef(false);
  const revoking = useRef(false);
  const attempt = useRef<{ signature: string; key: string } | null>(null);
  const create = useMutation({
    mutationFn: (expiresIn: number) => {
      const body = { name: name.trim(), scopes: [...scopes].sort(), makerspace: space ? Number(space) : null, expires_in_days: expiresIn };
      const signature = JSON.stringify(body);
      if (attempt.current?.signature !== signature) attempt.current = { signature, key: crypto.randomUUID() };
      return createAccessToken(body, attempt.current.key);
    },
    onError: error => {
      if (error instanceof StructuredApiError && error.status === 409
          && (error.code === "token_already_created" || error.code === "token_limit_reached")) {
        void queryClient.invalidateQueries({ queryKey: accessTokensKey });
      }
    },
    onSuccess: (created) => {
      attempt.current = null;
      setSecret(created.token); setName(""); setScopes([]); setSpace("");
      void queryClient.invalidateQueries({ queryKey: accessTokensKey });
    },
    onSettled: () => { creating.current = false; },
  });
  const revoke = useMutation({
    mutationFn: (target: { kind: "token" | "app"; id: number; name: string }) => target.kind === "token"
      ? revokeAccessToken(target.id) : disconnectApp(target.id),
    onSuccess: (_result, target) => {
      if (target.kind === "token" && create.error instanceof StructuredApiError
          && create.error.code === "token_already_created" && create.error.body.token_id === target.id) {
        attempt.current = null;
        create.reset();
      }
      void queryClient.invalidateQueries({ queryKey: accessTokensKey });
      void queryClient.invalidateQueries({ queryKey: connectedAppsKey });
    },
    onSettled: () => { revoking.current = false; },
  });
  if (tokens.error instanceof StructuredApiError && tokens.error.status === 401) {
    // Every read on this page is person-scoped; reload all of them, or apps and scopes stay on their 401.
    return <MemberAuthPanel onAuthenticated={() => queryClient.invalidateQueries({ queryKey: ["person"] })} />;
  }
  const options = catalog.data?.scopes ?? [];
  const revokeRefused = revoke.error && !isRetryable(revoke.error);
  const scopeLabels = new Map(options.map(option => [option.value, option.label]));
  const describeScopes = (values: string[]) => values.map(value => scopeLabels.get(value) ?? t`Permission label unavailable`).join(", ");
  const needsSpace = scopes.some((value) => options.find((option) => option.value === value)?.needs_space);
  const replay = create.error instanceof StructuredApiError && create.error.status === 409 && create.error.code === "token_already_created";
  const errors = placeFieldErrors(create.error, ["name", "scopes", "expires_in_days", ...(needsSpace ? ["makerspace"] : [])],
    replay ? t`This token was already created. If you did not receive it, revoke it before creating a replacement.` : "");
  const submit = () => {
    if (creating.current || expiresInDays === null || !name.trim() || !scopes.length || (needsSpace && !space)) return;
    creating.current = true;
    create.mutate(expiresInDays, { onSuccess: daysSent });
  };
  const closeConfirmation = () => { revoke.reset(); setConfirm(null); };
  const toggle = (value: string) => setScopes((current) => current.includes(value)
    ? current.filter((item) => item !== value) : [...current, value]);
  const liveTokens = (tokens.data ?? []).filter((token) => !token.revoked_at);
  return <><QueryErrors queries={[catalog]} />{<>
    <SettingsLayout standalone header={{ title: t`API access`, subtitle: t`Tokens and apps that act as you. They can never do more than you can.` }}
      state={{ status: tokens.isLoading ? "loading" : "ready" }} sections={[
        { id: "new-token", title: t`New personal access token`, rows: <div className="grid gap-3"><form className="grid gap-3" noValidate onSubmit={event => { event.preventDefault(); submit(); }}>
          <Field label={t`Name`} error={errors.on("name")}><input className="desk-input w-full" maxLength={120} value={name} onChange={(event) => setName(event.target.value)} /></Field>
          <fieldset className="grid gap-2" aria-describedby={errors.on("scopes") ? "token-scope-error" : undefined}><legend className="font-semibold text-ink">{t`What can it do?`}</legend>
            {catalog.isLoading ? <LogoLoader label={t`Loading what a token can do…`} size={48} className="min-h-16 py-3" /> : null}
            {options.map((option) => <label key={option.value} className="flex cursor-pointer items-start gap-3">
              <input type="checkbox" className="mt-1 h-4 w-4 accent-accent" checked={scopes.includes(option.value)}
                onChange={() => toggle(option.value)} />
              <span className="grid"><span className="font-semibold text-ink">{option.label}</span>
                <span className="text-xs text-muted">{option.description}</span></span>
            </label>)}
            {errors.on("scopes") ? <p id="token-scope-error" className="text-sm text-danger">{errors.on("scopes")}</p> : null}
          </fieldset>
          {needsSpace ? <Field label={t`Space (staff scopes apply to one space)`} error={errors.on("makerspace")}>
            <select className="desk-input w-full" value={space} onChange={(event) => setSpace(event.target.value)}>
              <option value="">{t`Choose a space`}</option>
              {(catalog.data?.staff_spaces ?? []).map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}
            </select></Field> : null}
          <Field label={t`Expires after (days, up to 365)`} error={typedDays.error ?? errors.on("expires_in_days")}>
            <input type="number" min={1} max={365} className="desk-input w-32" value={days.replace("\u0000", "")}
              onChange={(event) => setDays(boxText(event.target))}
              onBlur={() => { const read = readTypedNumber(days); if (read.state === "number") setDays(String(Math.min(365, Math.max(1, read.value)))); }} /></Field>
          <button type="submit" className="desk-button-primary" disabled={!validDays || !name.trim() || !scopes.length || (needsSpace && !space) || create.isPending}>{create.isPending ? <><BoxArt size={16} mono />{t`Creating…`}</> : t`Create token`}</button>
          {errors.general ? <ErrorText message={errors.general} onRetry={isRetryable(create.error) ? submit : undefined} /> : null}</form>
          {secret ? <ApiClientSecretReveal secret={secret} onDismiss={() => setSecret(null)} /> : null}
        </div> },
        { id: "tokens", title: t`My tokens`, rows: <div className="grid gap-2">
          {tokens.error ? <ErrorBlock error={tokens.error} onRetry={isRetryable(tokens.error) ? () => { void tokens.refetch(); } : undefined} /> : null}
          {liveTokens.map((token) => <ListRow key={token.id} title={token.name}
            meta={<><Trans>{ph({ describeScopes: describeScopes(token.scopes) })} · expires <RelativeTime inline date={token.expires_at} /></Trans> · {token.last_used_at
              ? <><Trans>last used <RelativeTime date={token.last_used_at} inline /></Trans></> : t`never used`}</>}
            right={<button type="button" className="desk-button" aria-label={t`Revoke ${ph({ tokenName: token.name })}`} disabled={revoke.isPending} onClick={() => setConfirm({ kind: "token", id: token.id, name: token.name })}>{t`Revoke`}</button>} />)}
          {tokens.isSuccess && !liveTokens.length ? <EmptyState message={t`No tokens. A token is shown once, right after you create it.`} /> : null}
        </div> },
        { id: "apps", title: t`Connected apps`, rows: <div className="grid gap-2">
          {apps.isLoading ? <LogoLoader label={t`Loading connected apps…`} size={48} className="min-h-16 py-3" /> : null}
          {apps.error ? <ErrorBlock error={apps.error} onRetry={isRetryable(apps.error) ? () => { void apps.refetch(); } : undefined} /> : null}
          {(apps.data ?? []).map((app) => <ListRow key={app.application_id} title={app.app_name}
            meta={<Trans>{ph({ spaceName: app.space_name })} · {ph({ describeScopes: describeScopes(app.scopes) })} · connected <RelativeTime date={app.granted_at} inline /></Trans>}
            right={<><StatusPill label={t`Connected`} tone="success" />
              <button type="button" className="desk-button" aria-label={t`Disconnect ${ph({ appName: app.app_name })}`} disabled={revoke.isPending} onClick={() => setConfirm({ kind: "app", id: app.application_id, name: app.app_name })}>{t`Disconnect`}</button></>} />)}
          {apps.isSuccess && !apps.data.length ? <EmptyState message={t`No apps are connected to your account.`} /> : null}
        </div> },
      ]} />
    <ConfirmDialog open={confirm !== null} tone="danger" pending={revoke.isPending} error={revoke.error}
      title={confirm?.kind === "app" ? t`Disconnect ${ph({ appName: confirm.name })}?` : t`Revoke ${ph({ tokenName: confirm?.name ?? "" })}?`}
      message={confirm?.kind === "app" ? t`The app loses access at once and must ask you again.` : t`Anything using it stops working at once.`}
      confirmLabel={revokeRefused ? t`Close` : revoke.error ? t`Retry` : confirm?.kind === "app" ? t`Disconnect` : t`Revoke`}
      onCancel={closeConfirmation} onConfirm={() => {
        if (revokeRefused) closeConfirmation();
        else if (confirm && !revoking.current) {
          revoking.current = true;
          revoke.mutate(confirm, { onSuccess: () => setConfirm(null) });
        }
      }} />
  </>}</>;
}
