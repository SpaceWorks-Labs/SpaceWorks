import { isRetryable, placeFieldErrors, StructuredApiError } from "../../../lib/api/errors";
import { QueryErrors } from "../../../components/ui/QueryErrors";
import { LogoLoader } from "../../../components/LogoLoader";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, ErrorText, Field, StatusPill } from "../../../components/ui";
import { formatDate } from "../../../lib/format";
import { guestErrorText, operationId } from "../../guestPasses/api";
import { communityKeys, communityMemberApi, type Consent, type Dependent, type GuardianTerms } from "../api";
import { GuardianLinkCard } from "./GuardianLinkCard";

/**
 * Guardian consent e-signature (decision 223 k): for each minor who names THIS account as guardian,
 * read the current text, tick to accept and type your full name. Renders nothing for anyone who is
 * nobody's guardian, or when the feature is off.
 */
export function GuardianConsentPanel({ makerspaceId }: { makerspaceId: number }) {
  return <><GuardianLinkCard makerspaceId={makerspaceId} /><GuardianConsents makerspaceId={makerspaceId} /></>;
}

function GuardianConsents({ makerspaceId }: { makerspaceId: number }) {
  const page = useQuery({ queryKey: communityKeys.guardian(makerspaceId), queryFn: () => communityMemberApi.guardian(makerspaceId), retry: false });
  if (page.isLoading) return <LogoLoader label={t`Loading guardian consent…`} />;
  if (page.error && isRetryable(page.error)) return <QueryErrors queries={[page]} />;
  if (page.isError || !page.data?.dependents.length) return null;
  return <section aria-labelledby="guardian-consent-title" className="desk-panel grid gap-4 p-5">
    <div><h2 id="guardian-consent-title" className="title-panel">{t`Guardian consent`}</h2>
      <p className="mt-1 text-sm text-muted">{t`You are named as the parent or guardian of the people below. They can take part once your consent is current.`}</p></div>
    {page.data.terms ? null : <p className="text-sm text-warn-ink">{t`The space hasn't published its consent text yet, so there is nothing to sign. Ask space staff.`}</p>}
    <ul className="grid gap-4">
      {page.data.dependents.map((dependent) => <DependentCard key={dependent.profile_id} makerspaceId={makerspaceId} dependent={dependent} terms={page.data.terms} />)}
    </ul>
  </section>;
}

/** One history line as one message with named dates (line-web-02-r2 F7, P1-F12): no `t` nested in a template. */
function consentHistoryText({ terms_version: version, signed_at, revoked_at, valid_until }: Consent) {
  const signed = formatDate(signed_at);
  if (revoked_at) {
    const withdrawn = formatDate(revoked_at);
    return t`Version ${version}, signed ${signed} · withdrawn ${withdrawn}`;
  }
  const until = formatDate(valid_until);
  return t`Version ${version}, signed ${signed} · valid until ${until}`;
}

function DependentCard({ makerspaceId, dependent, terms }: { makerspaceId: number; dependent: Dependent; terms: GuardianTerms | null }) {
  const client = useQueryClient();
  const [signing, setSigning] = useState(false);
  const [name, setName] = useState("");
  // The box belongs to the text it stands under: a newer text on the page is a new question (screens-07 r5 F4).
  const [acceptedVersion, setAcceptedVersion] = useState<string | null>(null);
  const accepted = terms !== null && acceptedVersion === terms.version;
  const [key, setKey] = useState(operationId);
  const [confirmWithdrawal, setConfirmWithdrawal] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const refresh = () => client.invalidateQueries({ queryKey: communityKeys.guardian(makerspaceId) });
  const sign = useMutation({
    mutationFn: () => communityMemberApi.sign(makerspaceId, dependent.profile_id, { signed_name: name.trim(), accepted: true, operation_id: key, terms_version: terms?.version }),
    onSuccess: () => { setSigning(false); setName(""); setAcceptedVersion(null); setKey(operationId()); return refresh(); },
    onError: (error) => {
      if (!(error instanceof StructuredApiError && error.code === "guardian_terms_changed")) return undefined;
      setAcceptedVersion(null);
      setKey(operationId());
      return refresh();
    },
  });
  const termsChanged = sign.error instanceof StructuredApiError && sign.error.code === "guardian_terms_changed";
  const revoke = useMutation({
    mutationFn: () => communityMemberApi.revoke(makerspaceId, dependent.profile_id),
    onSuccess: () => { setConfirmWithdrawal(false); setKey(operationId()); return refresh(); },
  });
  const leave = useMutation({
    mutationFn: () => communityMemberApi.leaveGuardian(makerspaceId, dependent.profile_id),
    onSuccess: (page) => client.setQueryData(communityKeys.guardian(makerspaceId), page),
  });
  const pending = sign.isPending || revoke.isPending || leave.isPending;
  const errors = placeFieldErrors(sign.error, ["signed_name"], sign.error instanceof StructuredApiError && sign.error.status === 409 && sign.error.code === "operation_id_reused"
    ? t`This signature belongs to a different consent record. Review the consent before trying again.` : sign.error ? guestErrorText(sign.error) : "");
  const valid = dependent.consent_state === "valid";
  return <li className="grid gap-3 rounded-2xl border border-line p-4">
    <div className="flex flex-wrap items-center gap-2">
      <p className="title-section">{dependent.dependent_name}</p>
      <StatusPill tone={valid ? "success" : "warn"} label={valid && dependent.consent_valid_until ? t`Consent until ${ph({ date: formatDate(dependent.consent_valid_until) })}` : valid ? t`Consent on file` : t`Consent needed`} />
    </div>
    <div className="flex flex-wrap gap-2">
      {terms ? <button type="button" className={valid ? "desk-button min-h-11" : "desk-button-brand min-h-11"} disabled={pending} aria-expanded={signing} onClick={() => setSigning((value) => !value)}>
        {valid ? t`Sign again` : t`Read and sign`}</button> : null}
      {valid ? <button type="button" className="desk-button-ghost min-h-11" disabled={pending} onClick={() => setConfirmWithdrawal(true)}>{t`Withdraw consent`}</button> : null}
      <button type="button" className="desk-button-ghost min-h-11" disabled={pending} onClick={() => { leave.reset(); setLeaving(true); }}>{t`I'm not the guardian`}</button>
    </div>
    {signing && terms ? <form className="grid gap-3" aria-label={t`Sign consent for ${ph({ dependentName: dependent.dependent_name })}`} onSubmit={(event) => { event.preventDefault(); if (accepted && name.trim() && !pending) sign.mutate(); }}>
      <p className="text-xs font-semibold uppercase text-muted">{t`Consent text, version ${ph({ version: terms.version })}`}</p>
      <div className="max-h-72 overflow-y-auto whitespace-pre-wrap break-words rounded-control border border-line p-3 text-sm text-ink" tabIndex={0}>{terms.body}</div>
      <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" className="h-5 w-5 accent-accent" checked={accepted} onChange={(event) => { if (termsChanged) sign.reset(); setAcceptedVersion(event.target.checked ? terms.version : null); }} />
        {t`I have read this and give my consent as ${ph({ dependentName: dependent.dependent_name })}'s parent or guardian`}</label>
      <Field label={t`Type your full name to sign`} error={errors.on("signed_name")}><input className="desk-input" autoComplete="name" value={name} onChange={(event) => setName(event.target.value)} /></Field>
      <div><button type="submit" className="desk-button-brand min-h-11" disabled={!accepted || !name.trim() || pending}>{sign.isPending ? t`Signing…` : t`Sign consent`}</button></div>
    </form> : null}
    {errors.general ? <ErrorText message={errors.general}
      onRetry={signing && name.trim() && accepted && !pending && sign.error && isRetryable(sign.error) ? () => sign.mutate() : undefined} /> : null}
    <ConfirmDialog open={confirmWithdrawal} title={t`Withdraw guardian consent?`} tone="danger"
      message={t`${ph({ dependentName: dependent.dependent_name })} will need current consent to take part again.`}
      confirmLabel={revoke.error && isRetryable(revoke.error) ? t`Retry` : t`Withdraw consent`} pending={revoke.isPending} error={revoke.error}
      onCancel={() => { revoke.reset(); setConfirmWithdrawal(false); }} onConfirm={() => revoke.mutate()} />
    <ConfirmDialog open={leaving} title={t`You are not ${ph({ dependentName: dependent.dependent_name })}'s guardian?`} tone="danger"
      message={t`Your account is disconnected at once, any consent you signed online for this person ends, and the space's staff are told. A signature given at the desk still counts until staff revoke it.`}
      confirmLabel={leave.error && isRetryable(leave.error) ? t`Retry` : t`I'm not the guardian`} pending={leave.isPending} error={leave.error}
      onCancel={() => setLeaving(false)} onConfirm={() => leave.mutate()} />
    {dependent.consents.length ? <details className="text-sm"><summary className="cursor-pointer text-muted">{t`Consent history`}</summary>
      <ul className="mt-2 grid gap-1 text-muted">{dependent.consents.map((consent) => <li key={consent.id}>
        {consentHistoryText(consent)}
      </li>)}</ul></details> : null}
  </li>;
}
