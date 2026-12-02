import { t } from "@lingui/core/macro";
import { StatusPill } from "../../../components/ui";
import { useProviderSettings } from "./providersApi";

/**
 * UX-D (decision 1100, backend item B1): two ways in are chosen at install and changed only on the server
 * (`manage.py set_login_methods`): staff two-step sign-in (`mfa_enabled`) and Clerk (`clerk_enabled`). Once the
 * login-methods endpoint returns them, they are shown here read-only with their real state; until then nothing is
 * claimed. Shares the Sign-in methods query (same key), so it adds no request.
 */
export function InstallTimeSignIn({ compact = false }: { compact?: boolean }) {
  const settings = useProviderSettings("login_methods");
  const values = settings.data?.values ?? {};
  const mfa = typeof values.mfa_enabled === "boolean" ? values.mfa_enabled : null;
  const clerk = typeof values.clerk_enabled === "boolean" ? values.clerk_enabled : null;
  if (mfa === null && clerk === null) return null;
  const pill = (on: boolean) => <StatusPill label={on ? t`On` : t`Off`} tone={on ? "success" : "neutral"} />;
  return <section aria-label={t`Set at install`} className="grid gap-2 text-sm">
    {compact ? null : <h4 className="font-semibold text-ink">{t`Set at install`}</h4>}
    <dl className="grid gap-2">
      {mfa !== null ? <div className="flex min-w-0 flex-wrap items-center gap-2"><dt className="text-ink">{t`Two-step sign-in for staff`}</dt><dd>{pill(mfa)}</dd>
        <dd className="w-full text-muted">{mfa ? t`On: a space can require it for its staff.` : t`Off for the whole deployment: no space can require it, even one that asks for it. Enrolled authenticators are kept.`}</dd></div> : null}
      {clerk !== null ? <div className="flex min-w-0 flex-wrap items-center gap-2"><dt className="text-ink">{t`Sign-in with Clerk`}</dt><dd>{pill(clerk)}</dd></div> : null}
    </dl>
    <p className="text-muted">{t`These are changed on the server with manage.py set_login_methods, not here.`}</p>
  </section>;
}
