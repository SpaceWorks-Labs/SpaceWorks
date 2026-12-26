import { ph, t } from "@lingui/core/macro";
import { useState, type FormEvent } from "react";
import { Field } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { actionErrorText } from "../platformSpaces/ActionDialog";
import { fieldError } from "./parityRequest";
import { useCreateOidcProvider, useUpdateOidcProvider, type OidcProvider, type OidcProviderBody, type OidcProviderKind } from "./ssoApi";
import { BoxArt } from "../../../components/BoxSpinner";
import { useUnsavedForm } from "../../../lib/unsavedWork";

type Form = Required<Omit<OidcProviderBody, "upstream_providers" | "client_secret" | "clear_client_secret">> & { upstream: string; client_secret: string };
const EMPTY: Form = { slug: "", display_name: "", issuer: "", jwks_url: "", client_id: "", is_enabled: true, allow_auto_link: true,
  kind: "oidc", hosted_project: "", firebase_api_key: "", firebase_auth_domain: "", upstream: "google", client_secret: "" };
// Which text fields each kind asks for. Supabase and Firebase derive issuer, key set and client ID (decision 949).
const KIND_FIELDS = {
  oidc: ["slug", "display_name", "issuer", "jwks_url", "client_id"],
  supabase: ["slug", "display_name", "hosted_project", "upstream"],
  firebase: ["slug", "display_name", "hosted_project", "firebase_api_key", "firebase_auth_domain", "upstream"],
  // Clerk (decision 1031): the frontend API URL and the OAuth application's client ID; issuer and key set are derived.
  clerk: ["slug", "display_name", "hosted_project", "client_id"],
} as const;
const SLUG = /^[-a-zA-Z0-9_]+$/;
type TextField = (typeof KIND_FIELDS)[OidcProviderKind][number];
const https = (value: string) => !value.trim() || value.trim().startsWith("https://");

const fromRow = (row: OidcProvider): Form => ({ slug: row.slug, display_name: row.display_name, issuer: row.issuer, jwks_url: row.jwks_url,
  client_id: row.client_id, is_enabled: row.is_enabled, allow_auto_link: row.allow_auto_link, kind: row.kind ?? "oidc",
  hosted_project: row.hosted_project ?? "", firebase_api_key: row.firebase_api_key ?? "", firebase_auth_domain: row.firebase_auth_domain ?? "",
  upstream: (row.upstream_providers ?? []).join(", "), client_secret: "" });
const providerNames = (upstream: string) => upstream.split(",").map(item => item.trim()).filter(Boolean);

/**
 * Add an OpenID Connect provider (Keycloak, Authentik, Azure AD, Okta…), Supabase Auth or Firebase Auth, or change
 * the one in `row`. A change sends only what differs, so a stored secret is replaced only when a new one is typed;
 * the server refuses a new short name or issuer once people have linked the provider.
 */
export function SsoProviderForm({ row, onDone, onClearSecret }: { row?: OidcProvider; onDone?: () => void; onClearSecret?: () => void }) {
  const add = useCreateOidcProvider();
  const change = useUpdateOidcProvider(row?.id ?? 0);
  const create = row ? change : add;
  const [form, setForm] = useState(() => row ? fromRow(row) : EMPTY);
  const sent = useUnsavedForm(form);
  const set = <K extends keyof Form>(key: K, value: Form[K]) => setForm(current => ({ ...current, [key]: value }));
  const fields: readonly TextField[] = KIND_FIELDS[form.kind];
  const local: Partial<Record<TextField, string>> = {
    slug: form.slug && !SLUG.test(form.slug) ? t`Use letters, digits, - and _ only.` : undefined,
    issuer: https(form.issuer) ? undefined : t`The issuer must start with https://.`,
    jwks_url: https(form.jwks_url) ? undefined : t`The key set address must start with https://.`,
    hosted_project: (form.kind === "supabase" || form.kind === "clerk") && !https(form.hosted_project) ? t`The project URL must start with https://.` : undefined,
  };
  const errorFor = (name: TextField) => local[name] ?? fieldError(create.error, name);
  const start = row ? fromRow(row) : EMPTY;
  const edits: Partial<OidcProviderBody> = {
    ...Object.fromEntries(fields.filter(name => name !== "upstream" && form[name].trim() !== start[name]).map(name => [name, form[name].trim()])),
    ...(fields.includes("upstream") && providerNames(form.upstream).join() !== providerNames(start.upstream).join() ? { upstream_providers: providerNames(form.upstream) } : {}),
    ...(form.allow_auto_link !== start.allow_auto_link ? { allow_auto_link: form.allow_auto_link } : {}),
    ...(form.kind === "clerk" && form.client_secret.trim() ? { client_secret: form.client_secret.trim() } : {}),
  };
  const valid = fields.every(name => form[name].trim()) && !fields.some(name => local[name]) && (!row || Object.keys(edits).length > 0);
  const general = create.error && !fields.some(name => fieldError(create.error, name)) ? actionErrorText(create.error) : "";
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!valid || create.isPending) return;
    if (row) { change.mutate(edits, { onSuccess: () => { sent(); toast(t`Provider saved.`); onDone?.(); } }); return; }
    const { upstream, client_secret, ...rest } = form;
    const body: OidcProviderBody = { ...rest };
    for (const name of fields) if (name !== "upstream") body[name] = form[name].trim();
    if (form.kind === "supabase" || form.kind === "firebase") body.upstream_providers = providerNames(upstream);
    if (form.kind === "clerk" && client_secret.trim()) body.client_secret = client_secret.trim();
    add.mutate(body, { onSuccess: () => { toast(t`Provider added.`); setForm(EMPTY); } });
  };
  const text = (name: TextField, label: string, hint?: string, max = 255) => fields.includes(name)
    ? <Field label={label} hint={hint} error={errorFor(name)}>
      <input className="desk-input" value={form[name]} maxLength={max} spellCheck={false} onChange={event => set(name, event.target.value)} />
    </Field> : null;
  const project = form.kind === "supabase"
    ? text("hosted_project", t`Supabase project URL`, t`From the project's API settings, for example https://abcd.supabase.co.`)
    : form.kind === "clerk"
      ? text("hosted_project", t`Clerk frontend API URL`, t`From the Clerk dashboard under API keys, for example https://clerk.example.com.`)
      : text("hosted_project", t`Firebase project ID`, undefined, 30);
  return <form className="grid gap-4 p-3" aria-label={row ? t`Edit ${ph({ providerDisplayName: row.display_name })}` : t`New sign-on provider`} onSubmit={submit} noValidate>
    <Field label={t`Kind`} hint={t`Supabase Auth, Firebase Auth and Clerk fill in the issuer and key set themselves.`}>
      <select className="desk-input" value={form.kind} disabled={Boolean(row)} onChange={event => {
        const kind = event.target.value as OidcProviderKind;
        // Clerk starts with email auto-link off (decision 1054): the Clerk instance must enforce verified email first.
        setForm(current => ({ ...current, kind, allow_auto_link: kind === "clerk" ? false : current.allow_auto_link }));
      }}>
        <option value="oidc">{t`OpenID Connect (Keycloak, Authentik, Azure AD, Okta, Auth0…)`}</option>
        <option value="supabase">{t`Supabase Auth`}</option>
        <option value="firebase">{t`Firebase Auth`}</option>
        <option value="clerk">{t`Clerk`}</option>
      </select>
    </Field>
    <div className="grid gap-4 sm:grid-cols-2">
      {text("display_name", t`Name on the sign-in button`, undefined, 80)}
      {text("slug", t`Short name`, t`Letters, digits, - and _ only. Linked sign-ins are stored under it.`, 40)}
      {text("issuer", t`Issuer`, t`Exactly as the provider issues it, trailing slash included.`)}
      {text("jwks_url", t`Key set address (JWKS)`)}
      {text("client_id", t`Client ID`, t`This deployment's client ID at the provider.`)}
      {form.kind === "oidc" ? null : project}
      {form.kind === "clerk" ? <Field label={row?.client_secret_set ? t`Replace the client secret` : t`Client secret`} hint={row?.client_secret_set
        ? t`A secret is stored. Type a new one to replace it, or leave this blank to keep it.`
        : t`From the Clerk OAuth application. Stored encrypted and never shown again; leave blank for a public application.`}>
        <input className="desk-input" type="password" autoComplete="off" value={form.client_secret} maxLength={4096}
          onChange={event => set("client_secret", event.target.value)} />
      </Field> : null}
      {text("firebase_api_key", t`Firebase web API key`, t`Public, from the project settings; not a secret.`, 128)}
      {text("firebase_auth_domain", t`Firebase auth domain`, t`For example my-project.firebaseapp.com.`)}
      {text("upstream", t`Sign-in choices`, t`Comma list, for example google,github.`)}
    </div>
    {row ? null : <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
      <input type="checkbox" checked={form.is_enabled} onChange={event => set("is_enabled", event.target.checked)} />{t`Turn it on now`}</label>}
    <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
      <input type="checkbox" checked={form.allow_auto_link} onChange={event => set("allow_auto_link", event.target.checked)} />
      {t`Link a first sign-in to an existing account when both emails are verified`}</label>
    {general ? <p role="alert" className="text-sm text-danger">{general}</p> : null}
    <div className="flex flex-wrap gap-2">
      <button type="submit" className="desk-button-primary w-full sm:w-fit" disabled={!valid || create.isPending}>
        {create.isPending ? <><BoxArt size={16} mono />{row ? t`Saving…` : t`Adding…`}</> : row ? t`Save provider` : t`Add provider`}
      </button>
      {row ? <button type="button" className="desk-button w-full sm:w-fit" disabled={create.isPending} onClick={onDone}>{t`Cancel`}</button> : null}
      {row?.kind === "clerk" && row.client_secret_set && onClearSecret
        ? <button type="button" className="desk-button-danger-outline w-full sm:w-fit" disabled={create.isPending}
          aria-label={t`Clear the secret of ${ph({ providerDisplayName: row.display_name })}`} onClick={onClearSecret}>{t`Clear secret…`}</button> : null}
    </div>
  </form>;
}
