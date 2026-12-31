import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";

import { Callout, ConfirmDialog, ErrorText, Field, Modal } from "../../../components/ui";
import { isRetryable, placeFieldErrors, StructuredApiError } from "../../../lib/api/errors";
import { guestErrorText, operationId } from "../../guestPasses/api";
import { communityKeys, communityStaffApi, type Consent, type MinorInput, type MinorProfile } from "../api";
import { QueryErrors } from "../../../components/ui/QueryErrors";
import { BoxArt } from "../../../components/BoxSpinner";
import { alreadyRecorded, ChangedMinorNotice, changedMinor } from "./ChangedMinorNotice";
import { dialled } from "./dialled";

const GUARDIAN_FIELDS = ["guardian_name", "guardian_email", "guardian_phone"] as const;
type GuardianChange = NonNullable<MinorInput["guardian_change"]>;
type GuardianDraft = Record<(typeof GUARDIAN_FIELDS)[number], string>;

const guardianOf = (minor?: MinorProfile): GuardianDraft => ({ guardian_name: minor?.guardian_name || minor?.guardian_account_name || "",
  guardian_email: minor?.guardian_email ?? "", guardian_phone: minor?.guardian_phone ?? "" });

/** Only what staff changed (screens-07 F1). A cleared contact is sent with who the guardian is, so nobody is dropped by a blank. */
function guardianChanges(draft: GuardianDraft, saved: GuardianDraft, linkedAccount: number | null): Partial<MinorInput> {
  const changed = GUARDIAN_FIELDS.filter((name) => draft[name].trim() !== saved[name].trim());
  if (!changed.length) return {};
  const values = Object.fromEntries(changed.map((name) => [name, draft[name].trim()])) as Partial<MinorInput>;
  if (changed.includes("guardian_name")) return values;
  return linkedAccount !== null ? { ...values, guardian_user_id: linkedAccount }
    : draft.guardian_name.trim() ? { ...values, guardian_name: draft.guardian_name.trim() } : values;
}

const same = (one = "", other = "") => one.trim().toLowerCase() === other.trim().toLowerCase();

const NOBODY: GuardianDraft = { guardian_name: "", guardian_email: "", guardian_phone: "" };

/** Which details say something new about who the guardian is: a replaced one, and an added one once somebody signed, so that
 *  small steps never pass the consent on (screens-07 r6 F1). The account's own name and address, and the signer's name where none is recorded, do not. */
function guardianDiffers(draft: GuardianDraft, saved: GuardianDraft, minor?: MinorProfile) {
  if (!minor) return { email: false, name: false, any: false };
  const linked = minor.guardian_user_id !== null;
  const signed = minor.current_consent_id !== null;
  const typed = (name: keyof GuardianDraft) => Boolean(draft[name].trim());
  const name = (Boolean(saved.guardian_name) || signed) && typed("guardian_name") && !same(draft.guardian_name, saved.guardian_name)
    && !(linked && same(draft.guardian_name, minor.guardian_account_name)) && !(!linked && !saved.guardian_name && minor.current_consent_signer && same(draft.guardian_name, minor.current_consent_signer));
  const email = (Boolean(saved.guardian_email) || linked || signed) && typed("guardian_email") && !same(draft.guardian_email, saved.guardian_email)
    && !(minor.guardian_account_email && same(draft.guardian_email, minor.guardian_account_email));
  const phone = (Boolean(saved.guardian_phone) || signed) && typed("guardian_phone") && dialled(draft.guardian_phone) !== dialled(saved.guardian_phone);
  return { email, name, any: name || email || phone };
}

/** Any changed name or contact: the same guardian, or another person? (decision 2324) */
function GuardianChangeQuestion({ minor, disconnects, keepsContact, value, onChange }: {
  minor: MinorProfile; disconnects: boolean; keepsContact: boolean; value: GuardianChange | null; onChange: (value: GuardianChange) => void;
}) {
  const account = minor.guardian_account_name || minor.guardian_account_email || "";
  return <fieldset className="grid gap-2 rounded-2xl border border-line p-3">
    <legend className="px-1 text-sm font-semibold text-ink">{t`Is this the same guardian?`}</legend>
    {minor.current_consent_signer ? <p className="text-sm text-muted [overflow-wrap:anywhere]">{t`${ph({ name: minor.current_consent_signer })} signed the consent on file.`}</p> : null}
    <label className="flex min-h-11 items-center gap-3 text-sm"><input type="radio" name="guardian-change" className="h-5 w-5 accent-accent" checked={value === "correction"} onChange={() => onChange("correction")} />
      {t`Yes, this is the same person`}</label>
    <label className="flex min-h-11 items-center gap-3 text-sm"><input type="radio" name="guardian-change" className="h-5 w-5 accent-accent" checked={value === "another_person"} onChange={() => onChange("another_person")} />
      {t`No, this is another person`}</label>
    {value === "correction" && keepsContact ? <p className="text-sm text-muted">{t`Check the e-mail and phone too. They stay as recorded.`}</p> : null}
    {value === "correction" && disconnects ? <Callout size="inline" tone="warn" lead={minor.guardian_account_email ? t`The account of ${ph({ name: account })} will be disconnected.` : t`The connected account is disconnected if this is not its address.`}
      body={t`Any consent that account signed ends. We send a link to the new address when no consent is on file.`} /> : null}
    {value === "another_person" ? <Callout size="inline" tone="warn" lead={t`Saving ends any consent on file.`}
      body={t`The new guardian has to sign again. Fill in their name and phone.`} /> : null}
  </fieldset>;
}

/** Record a person as a minor, with a birth date or an "under age" declaration, or correct the record of `minor`. */
export function RecordMinorDialog({ makerspaceId, minor: opened, onClose, onSaved }: {
  makerspaceId: number; minor?: MinorProfile; onClose: () => void; onSaved: (profile: MinorProfile) => void;
}) {
  const [minor, setMinor] = useState(opened);
  const [changed, setChanged] = useState<"stale" | "already" | null>(null);
  const saved = guardianOf(minor);
  const [person, setPerson] = useState("");
  const [birth, setBirth] = useState("");
  const [declared, setDeclared] = useState(minor?.declared_under_age ?? false);
  const [guardian, setGuardian] = useState(saved);
  const [change, setChange] = useState<GuardianChange | null>(null);
  const [removing, setRemoving] = useState(false);
  const differs = guardianDiffers(guardian, saved, minor);
  const asksChange = Boolean(minor) && (differs.any || change === "another_person");
  const answer = asksChange ? change : null;
  const guardianInput: Partial<MinorInput> = answer === "another_person"
    ? { guardian_change: answer, ...Object.fromEntries(GUARDIAN_FIELDS.map((name) => [name, guardian[name].trim()])) }
    : { ...guardianChanges(guardian, saved, minor?.guardian_user_id ?? null), ...(answer ? { guardian_change: answer } : {}) };
  // Another person starts without the previous guardian's details; going back restores them.
  const answerChange = (next: GuardianChange | null, draft = guardian) => {
    const from = change === "another_person" ? NOBODY : saved;
    const to = next === "another_person" ? NOBODY : saved;
    setGuardian(Object.fromEntries(GUARDIAN_FIELDS.map((name) => [name, draft[name] === from[name] ? to[name] : draft[name]])) as GuardianDraft);
    setChange(next);
  };
  // Typing the recorded detail back takes the answer back with it.
  const edit = (name: keyof GuardianDraft, value: string) => {
    const draft = { ...guardian, [name]: value };
    if (change && value.trim() && same(value, saved[name]) && !guardianDiffers(draft, saved, minor).any) answerChange(null, draft);
    else setGuardian(draft);
  };
  // Someone else saved first, or this person already has a record: go on from the current one and keep every field staff
  // typed (screens-07 r4 F1, r5 F1). A bare "under age" tick does not take the place of a recorded birth date.
  const adopt = (error: unknown) => {
    const current = changedMinor(error);
    if (!current) return;
    const shown = change === "another_person" ? NOBODY : saved;
    const next = guardianOf(current);
    setGuardian(Object.fromEntries(GUARDIAN_FIELDS.map((name) => [name, guardian[name] === shown[name] ? next[name] : guardian[name]])) as GuardianDraft);
    if (minor ? declared === minor.declared_under_age : declared && !current.cleared_at) setDeclared(current.declared_under_age);
    setChange(null);
    setRemoving(false);
    setMinor(current);
    setChanged(alreadyRecorded(error) ? "already" : "stale");
  };
  const save = useMutation({
    mutationFn: () => {
      const who = person.trim();
      const ref: MinorInput = minor ? { user_id: minor.user_id, record_version: minor.record_version } : /^\d+$/.test(who) ? { user_id: Number(who) } : { user_email: who };
      const age: MinorInput = declared ? (minor?.declared_under_age && !minor.cleared_at ? {} : { declared_under_age: true }) : birth ? { date_of_birth: birth } : {};
      return communityStaffApi.recordMinor(makerspaceId, { ...ref, ...guardianInput, ...age });
    },
    onMutate: () => setChanged(null), onSuccess: onSaved, onError: adopt,
  });
  const remove = useMutation({ mutationFn: (of: MinorProfile) => communityStaffApi.recordMinor(makerspaceId, { user_id: of.user_id, record_version: of.record_version, remove_guardian: true }),
    onMutate: () => setChanged(null), onSuccess: onSaved, onError: adopt });
  // A guardian on record always keeps a name to go by; taking them off is the separate action below.
  const nameCleared = answer !== "another_person" && !guardian.guardian_name.trim() && (Boolean(saved.guardian_name)
    || GUARDIAN_FIELDS.some((name) => saved[name] && !guardian[name].trim()));
  const named = GUARDIAN_FIELDS.some((name) => guardian[name].trim());
  const ready = !nameCleared && !(asksChange && !answer) && (answer !== "another_person" || named) && (minor && !minor.cleared_at ? Boolean(Object.keys(guardianInput).length || birth || declared !== minor.declared_under_age) && !(minor.declared_under_age && !declared && !birth)
    : Boolean((minor || person.trim()) && (declared || birth)));
  const errors = placeFieldErrors(save.error, ["user_id", "user_email", "date_of_birth", ...GUARDIAN_FIELDS],
    save.error ? guestErrorText(save.error) : "");
  return <><Modal open title={minor ? t`Edit the record of ${ph({ userName: minor.user_name })}` : t`Record a minor`} busy={save.isPending} onClose={onClose} footer={<div className="flex flex-wrap justify-end gap-2">
    <button type="button" className="desk-button" disabled={save.isPending} onClick={onClose}>{t`Cancel`}</button>
    <button type="button" className="desk-button-primary" disabled={!ready || save.isPending} onClick={() => save.mutate()}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save`}</button>
  </div>}>
    <div className="grid gap-4">
      {changed && minor ? <ChangedMinorNotice minor={minor} already={changed === "already"} /> : null}
      {minor ? null : <Field label={t`Their e-mail or account number`} error={errors.on("user_email") ?? errors.on("user_id")}><input className="desk-input" autoComplete="off" value={person} onChange={(event) => setPerson(event.target.value)} /></Field>}
      <Field label={t`Date of birth`} error={errors.on("date_of_birth")}
        hint={minor && !minor.declared_under_age && (birth || declared) ? t`This replaces the recorded date. Only the age is shown afterwards.` : minor && !minor.cleared_at && !minor.declared_under_age ? t`Leave this blank to keep the recorded date. Only the age is shown afterwards.` : t`Only the age is shown afterwards.`}>
        <input className="desk-input" type="date" disabled={declared} value={birth} onChange={(event) => setBirth(event.target.value)} /></Field>
      <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" className="h-5 w-5 accent-accent" checked={declared} onChange={(event) => setDeclared(event.target.checked)} />
        {t`Record "under age" without a birth date`}</label>
      <fieldset className="grid gap-3"><legend className="text-sm font-semibold text-ink">{t`Guardian`}</legend>
        <Field label={t`Guardian's name`} error={nameCleared ? t`Type a name, or use "Remove guardian" to take the guardian off this record.` : errors.on("guardian_name")}><input className="desk-input" value={guardian.guardian_name} onChange={(event) => edit("guardian_name", event.target.value)} /></Field>
        <Field label={t`Guardian's e-mail`} error={errors.on("guardian_email")} hint={minor?.guardian_user_id ? t`This guardian signs with the account of ${ph({ name: minor.guardian_account_name || minor.guardian_account_email || "" })}.` : t`We send a link to a new address when no consent is on file. After signing in with it they can sign online.`}>
          <input className="desk-input" type="email" value={guardian.guardian_email} onChange={(event) => edit("guardian_email", event.target.value)} /></Field>
        <Field label={t`Guardian's phone`} error={errors.on("guardian_phone")}><input className="desk-input" type="tel" value={guardian.guardian_phone} onChange={(event) => edit("guardian_phone", event.target.value)} /></Field>
        {minor && asksChange ? <GuardianChangeQuestion minor={minor} disconnects={differs.email && minor.guardian_user_id !== null}
          keepsContact={differs.name && (["guardian_email", "guardian_phone"] as const).some((name) => saved[name] && guardian[name] === saved[name])} value={change} onChange={answerChange} /> : null}
        {minor && !minor.cleared_at && (minor.guardian_user_id !== null || GUARDIAN_FIELDS.some((name) => saved[name])) ? <button type="button" className="desk-button-danger-outline min-h-11 justify-self-start" disabled={save.isPending}
          onClick={() => { remove.reset(); setRemoving(true); }}>{t`Remove guardian`}</button> : null}
      </fieldset>
      {errors.general && !changedMinor(save.error) ? <ErrorText message={errors.general}
        onRetry={save.error && isRetryable(save.error) ? () => save.mutate() : undefined} /> : null}
    </div>
  </Modal>
  {minor ? <ConfirmDialog open={removing} tone="danger" title={t`Remove the guardian of ${ph({ userName: minor.user_name })}?`} confirmLabel={t`Remove guardian`}
    message={t`The guardian's name and contact details are erased and any consent on file ends. The minor is refused until a new guardian signs.`
      + (minor.guardian_user_id === null && !minor.guardian_email ? ` ${t`No e-mail address is stored for this guardian, so they are not told.`}` : "")}
    pending={remove.isPending} error={remove.error} onCancel={() => setRemoving(false)} onConfirm={() => remove.mutate(minor)} /> : null}</>;
}

/** A guardian signed on paper or in person: record it against the CURRENT consent text. */
export function DeskConsentDialog({ makerspaceId, minor: opened, onClose, onSaved }: {
  makerspaceId: number; minor: MinorProfile; onClose: () => void; onSaved: (consent: Consent) => void;
}) {
  const [minor, setMinor] = useState(opened);
  const [name, setName] = useState(minor.guardian_name);
  const [key, setKey] = useState(operationId);
  // The signature counts for the text shown here, so a newer one asks again (screens-07 r5 F4).
  const terms = useQuery({ queryKey: communityKeys.terms(makerspaceId), queryFn: () => communityStaffApi.terms(makerspaceId) });
  const version = terms.data?.find((text) => text.is_active)?.version;
  const [acceptedVersion, setAcceptedVersion] = useState<string | null>(null);
  const accepted = acceptedVersion === (version ?? "");
  const save = useMutation({ mutationFn: () => communityStaffApi.recordConsent(makerspaceId, minor.id, { signed_name: name.trim(), accepted, operation_id: key, record_version: minor.record_version, terms_version: version }), onSuccess: onSaved,
    // Another guardian may be on record now, so whose signature it is has to be confirmed again (screens-07 r4 F1).
    onError: (error) => {
      if (error instanceof StructuredApiError && error.code === "guardian_terms_changed") {
        setAcceptedVersion(null);
        setKey(operationId());
        void terms.refetch();
      }
      const current = changedMinor(error);
      if (!current) return;
      if (name === minor.guardian_name) setName(current.guardian_name);
      setAcceptedVersion(null);
      setMinor(current);
    } });
  const changed = Boolean(changedMinor(save.error));
  const errors = placeFieldErrors(save.error, ["signed_name"], save.error ? guestErrorText(save.error) : "");
  return <Modal open title={t`Desk signature for ${ph({ userName: minor.user_name })}`} busy={save.isPending} onClose={onClose} footer={<div className="flex flex-wrap justify-end gap-2">
    <button type="button" className="desk-button" disabled={save.isPending} onClick={onClose}>{t`Cancel`}</button>
    <button type="button" className="desk-button-primary" disabled={!name.trim() || !accepted || !terms.isSuccess || save.isPending} onClick={() => save.mutate()}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Record signature`}</button>
  </div>}>
    <div className="grid gap-4">
      {changed ? <ChangedMinorNotice minor={minor} /> : null}
      <p className="text-sm text-muted">{t`Use this when the guardian signed the current consent text on paper or in front of you.`}</p>
      {version ? <p className="text-sm font-semibold text-ink">{t`The current text is version ${version}. A signature on another version doesn't count.`}</p> : null}
      <QueryErrors queries={[terms]} />
      <Field label={t`Guardian's full name as signed`} error={errors.on("signed_name")}><input className="desk-input" value={name} onChange={(event) => setName(event.target.value)} /></Field>
      <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" className="h-5 w-5 accent-accent" checked={accepted} disabled={!terms.isSuccess} onChange={(event) => setAcceptedVersion(event.target.checked ? version ?? "" : null)} />
        {t`The guardian read and accepted the current consent text`}</label>
      {errors.general && !changed ? <ErrorText message={errors.general}
        onRetry={save.error && isRetryable(save.error) ? () => save.mutate() : undefined} /> : null}
    </div>
  </Modal>;
}
