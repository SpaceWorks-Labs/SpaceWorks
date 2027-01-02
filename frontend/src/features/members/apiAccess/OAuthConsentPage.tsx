// /oauth/authorize (#196): the consent screen an app sends you to. It shows the app, its space
// and what it asks for; Allow asks for a fresh sign-in check, then hands you back to the app.
import { ph, t } from "@lingui/core/macro";
import { useRef } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";

import { CenteredCardLayout } from "../../../components/layouts";
import { ErrorText } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { MemberAuthPanel } from "../MemberAuthPanel";
import { decideConsent, previewConsent } from "./personalApiAccessApi";
import { isRetryable } from "../../../lib/api/errors";
import { requireUrl, safeAppRedirect } from "../../../lib/urlSafety";

export function OAuthConsentPage() {
  const query = useLocation().search.replace(/^\?/, "");
  const preview = useQuery({ queryKey: ["oauth-consent", query], queryFn: () => previewConsent(query), retry: false });
  const submitting = useRef(false);
  const decide = useMutation({
    mutationFn: (allow: boolean) => decideConsent(query, allow),
    onSuccess: (result) => { window.location.assign(requireUrl(safeAppRedirect(result.redirect_to), t`The app address is invalid.`)); },
    onSettled: () => { submitting.current = false; },
  });
  if (preview.error instanceof StructuredApiError && preview.error.status === 401) {
    return <MemberAuthPanel onAuthenticated={() => { void preview.refetch(); }} />;
  }
  const app = preview.data;
  const submit = (allow: boolean) => {
    if (!app || submitting.current) return;
    submitting.current = true;
    decide.mutate(allow);
  };
  return <CenteredCardLayout media={{ icon: "KeyRound", tone: "accent" }} eyebrow={t`Connect an app`}
    title={app ? t`${ph({ appName: app.app_name })} wants to act as you` : t`Connect an app`}
    state={preview.isLoading ? { status: "loading" } : { status: "ready" }}
    body={app ? t`Registered by ${ph({ spaceName: app.space_name })}. It can do only what you could do yourself, and you can disconnect it any time under API access.`
      : preview.error && isRetryable(preview.error) ? t`This app request could not be read. Go back to the app and try again.` : null}
    content={<>
      {app ? <ul className="grid gap-2">{app.scopes.map((scope) => <li key={scope.value} className="grid">
        <span className="font-semibold text-ink">{scope.label}</span>
        <span className="text-xs text-muted">{scope.description}</span></li>)}</ul> : null}
      {app ? <p className="mt-3 text-xs text-muted [overflow-wrap:anywhere]">{t`You will return to ${ph({ redirectUri: app.redirect_uri })}`}</p> : null}
      {preview.error && !(preview.error instanceof StructuredApiError && preview.error.status === 401)
        ? <ErrorText message={preview.error.message} onRetry={isRetryable(preview.error) ? () => { void preview.refetch(); } : undefined} /> : null}
      {decide.error ? <ErrorText message={decide.error.message}
        onRetry={isRetryable(decide.error) && decide.variables !== undefined ? () => submit(decide.variables!) : undefined} /> : null}
    </>}
    primary={preview.error && !app ? { label: t`Go to your account`, href: "/member" } : { label: t`Allow`, onClick: () => submit(true), pending: decide.isPending, pendingLabel: t`Connecting…`,
      disabled: !app, disabledReason: t`The app request is not valid.` }}
    escape={app ? { label: t`Deny`, onClick: () => submit(false), disabled: decide.isPending } : undefined} />;
}
