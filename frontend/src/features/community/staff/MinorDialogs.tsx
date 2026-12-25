import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { Callout, ConfirmDialog, ErrorText, Field, Modal } from "../../../components/ui";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { guestErrorText, operationId } from "../../guestPasses/api";
import { communityStaffApi, type Consent, type MinorInput, type MinorProfile } from "../api";
import { BoxArt } from "../../../components/BoxSpinner";
import { alreadyRecorded, ChangedMinorNotice, changedMinor } from "./ChangedMinorNotice";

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

/** The digits of a number: "+1 555-0100" and "001 5550100" are one phone. */
const dialled = (phone: string) => phone.replace(/\D/g, "").replace(/^00/, "");

/** A new address, or a new number or name next to only a phone: the same guardian, or another person? (decision 2291) */
function GuardianChangeQuestion({ minor, byPhone, value, onChange }: {
  minor: MinorProfile; byPhone: boolean; value: GuardianChange | null; onChange: (value: GuardianChange) => void;
}) {
  const account = minor.guardian_account_name || minor.guardian_account_email || "";
  const disconnects = minor.guardian_user_id !== null;
  return <fieldset className="grid gap-2 rounded-2xl border border-line p-3">
    <legend className="px-1 text-sm font-semibold text-ink">{t`Is this the same guardian?`}</legend>
    <label className="flex min-h-11 items-center gap-3 text-sm"><input type="radio" name="guardian-change" className="h-5 w-5 accent-accent" checked={value === "correction"} onChange={() => onChange("correction")} />
      {byPhone ? t`Yes, this is the same person` : t`Yes, I'm correcting the address`}</label>
    <label className="flex min-h-11 items-center gap-3 text-sm"><input type="radio" name="guardian-change" className="h-5 w-5 accent-accent" checked={value === "another_person"} onChange={() => onChange("another_person")} />
      {t`No, this is another person`}</label>
    {value === "correction" && disconnects ? <Callout size="inline" tone="warn" lead={minor.guardian_account_email ? t`The account of ${ph({ name: account })} will be disconnected.` : t`The connected account is disconnected if this is not its address.`}
      body={t`Any consent that account signed ends, and we send a link to the new address.`} /> : null}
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
  // The contact below still belongs to the person named before, with or without a consent on file (screens-07 r2 F3).
  const otherGuardian = change !== "another_person" && Boolean(saved.guardian_name && guardian.guardian_name.trim() && !same(guardian.guardian_name, saved.guardian_name)
    && !(minor?.guardian_account_name && same(guardian.guardian_name, minor.guardian_account_name)));
  const matchesAccount = Boolean(minor?.guardian_account_email) && same(guardian.guardian_email, minor?.guardian_account_email);
  // Only a phone says who signed, and a family shares it: a new number or a name may be somebody else (screens-07 r4 F4).
  const byPhone = Boolean(minor?.current_consent_id && minor.guardian_user_id === null && saved.guardian_phone && !saved.guardian_name && !saved.guardian_email
    && (guardian.guardian_name.trim() || (guardian.guardian_phone.trim() && dialled(guardian.guardian_phone) !== dialled(saved.guardian_phone))));
  const asksChange = byPhone || Boolean(minor && guardian.guardian_email.trim() && !same(guardian.guardian_email, saved.guardian_email)
    && (saved.guardian_email || minor.guardian_user_id !== null) && !otherGuardian && !matchesAccount);
  const answer = asksChange ? change : null;
  const guardianInput: Partial<MinorInput> = answer === "another_person"
    ? { guardian_change: answer, ...Object.fromEntries(GUARDIAN_FIELDS.map((name) => [name, guardian[name].trim()])) }
    : { ...guardianChanges(guardian, saved, minor?.guardian_user_id ?? null), ...(answer ? { guardian_change: answer } : {}) };
  // Another person starts without the previous guardian's name and phone; going back restores them.
  const answerChange = (next: GuardianChange | null, email = guardian.guardian_email) => {
    const blank = { guardian_name: "", guardian_phone: "" };
    const [from, to] = next === "another_person" ? [saved, blank] : [blank, saved];
    const swap = (name: "guardian_name" | "guardian_phone") => next !== change && (next === "another_person" || change === "another_person") && guardian[name] === from[name] ? to[name] : guardian[name];
    setGuardian({ guardian_name: swap("guardian_name"), guardian_email: email, guardian_phone: swap("guardian_phone") });
    setChange(next);
  };
  // Someone else saved first, or this person already has a record: go on from the current one and keep every field staff
  // typed (screens-07 r4 F1, r5 F1). A bare "under age" tick does not take the place of a recorded birth date.
  const adopt = (error: unknown) => {
    const current = changedMinor(error);
    if (!current) return;
    const shown = change === "another_person" ? { ...saved, guardian_name: "", guardian_phone: "" } : saved;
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
  // Without a recorded name the e-mail, else the phone, says who the guardian is (screens-07 r3 F2). A new one asks above.
  const contactGone = saved.guardian_email ? !guardian.guardian_email.trim()
    : saved.guardian_phone ? !guardian.guardian_phone.trim() : Boolean(guardian.guardian_name.trim());
  const endsConsent = Boolean(minor?.current_consent_id) && !asksChange && (otherGuardian || (!saved.guardian_name && minor?.guardian_user_id === null && contactGone));
  // A guardian on record always keeps a name to go by; taking them off is the separate action below.
  const nameCleared = answer !== "another_person" && !guardian.guardian_name.trim() && (Boolean(saved.guardian_name)
    || GUARDIAN_FIELDS.some((name) => saved[name] && !guardian[name].trim()));
  const ready = !nameCleared && !(asksChange && !answer) && (minor && !minor.cleared_at ? Boolean(Object.keys(guardianInput).length || birth || declared !== minor.declared_under_age) && !(minor.declared_under_age && !declared && !birth)
    : Boolean((minor || person.trim()) && (declared || birth)));
  const question = (of: MinorProfile) => <GuardianChangeQuestion minor={of} byPhone={byPhone} value={change} onChange={answerChange} />;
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
        hint={minor && !minor.cleared_at && !minor.declared_under_age ? t`Leave this blank to keep the recorded date. Only the age is shown afterwards.` : t`Only the age is shown afterwards.`}>
        <input className="desk-input" type="date" disabled={declared} value={birth} onChange={(event) => setBirth(event.target.value)} /></Field>
      <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" className="h-5 w-5 accent-accent" checked={declared} onChange={(event) => setDeclared(event.target.checked)} />
        {t`Record "under age" without a birth date`}</label>
      <fieldset className="grid gap-3"><legend className="text-sm font-semibold text-ink">{t`Guardian`}</legend>
        <Field label={t`Guardian's name`} error={nameCleared ? t`Type a name, or use "Remove guardian" to take the guardian off this record.` : errors.on("guardian_name")}><input className="desk-input" value={guardian.guardian_name} onChange={(event) => setGuardian({ ...guardian, guardian_name: event.target.value })} /></Field>
        {otherGuardian || endsConsent ? <Callout size="inline" tone="warn" lead={endsConsent ? t`Saving ends the consent on file.` : t`Is this a different person?`}
          body={endsConsent ? t`A new guardian has to sign again. Check the e-mail and phone below too.` : t`The e-mail and phone below belong to the guardian recorded before. Change or clear them.`} /> : null}
        <Field label={t`Guardian's e-mail`} error={errors.on("guardian_email")} hint={minor?.guardian_user_id ? t`This guardian signs with the account of ${ph({ name: minor.guardian_account_name || minor.guardian_account_email || "" })}.` : t`We send a link to this address. After signing in with it they can sign the consent online.`}>
          <input className="desk-input" type="email" value={guardian.guardian_email} onChange={(event) => answerChange(same(event.target.value, saved.guardian_email) ? null : change, event.target.value)} /></Field>
        {minor && asksChange && !byPhone ? question(minor) : null}
        <Field label={t`Guardian's phone`} error={errors.on("guardian_phone")}><input className="desk-input" type="tel" value={guardian.guardian_phone} onChange={(event) => setGuardian({ ...guardian, guardian_phone: event.target.value })} /></Field>
        {minor && byPhone ? question(minor) : null}
        {minor && !minor.cleared_at && (minor.guardian_user_id !== null || GUARDIAN_FIELDS.some((name) => saved[name])) ? <button type="button" className="desk-button-danger-outline min-h-11 justify-self-start" disabled={save.isPending}
          onClick={() => { remove.reset(); setRemoving(true); }}>{t`Remove guardian`}</button> : null}
      </fieldset>
      {errors.general && !changedMinor(save.error) ? <ErrorText message={errors.general}
        onRetry={save.error && isRetryable(save.error) ? () => save.mutate() : undefined} /> : null}
    </div>
  </Modal>
  {minor ? <ConfirmDialog open={removing} tone="danger" title={t`Remove the guardian of ${ph({ userName: minor.user_name })}?`} confirmLabel={t`Remove guardian`}
    message={t`The guardian's name and contact details are erased and any consent on file ends. The minor is refused until a new guardian signs.`}
    pending={remove.isPending} error={remove.error} onCancel={() => setRemoving(false)} onConfirm={() => remove.mutate(minor)} /> : null}</>;
}

/** A guardian signed on paper or in person: record it against the CURRENT consent text. */
export function DeskConsentDialog({ makerspaceId, minor: opened, onClose, onSaved }: {
  makerspaceId: number; minor: MinorProfile; onClose: () => void; onSaved: (consent: Consent) => void;
}) {
  const [minor, setMinor] = useState(opened);
  const [name, setName] = useState(minor.guardian_name);
  const [accepted, setAccepted] = useState(false);
  const [key] = useState(operationId);
  const save = useMutation({ mutationFn: () => communityStaffApi.recordConsent(makerspaceId, minor.id, { signed_name: name.trim(), accepted, operation_id: key, record_version: minor.record_version }), onSuccess: onSaved,
    // Another guardian may be on record now, so whose signature it is has to be confirmed again (screens-07 r4 F1).
    onError: (error) => {
      const current = changedMinor(error);
      if (!current) return;
      if (name === minor.guardian_name) setName(current.guardian_name);
      setAccepted(false);
      setMinor(current);
    } });
  const changed = Boolean(changedMinor(save.error));
  const errors = placeFieldErrors(save.error, ["signed_name"], save.error ? guestErrorText(save.error) : "");
  return <Modal open title={t`Desk signature for ${ph({ userName: minor.user_name })}`} busy={save.isPending} onClose={onClose} footer={<div className="flex flex-wrap justify-end gap-2">
    <button type="button" className="desk-button" disabled={save.isPending} onClick={onClose}>{t`Cancel`}</button>
    <button type="button" className="desk-button-primary" disabled={!name.trim() || !accepted || save.isPending} onClick={() => save.mutate()}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Record signature`}</button>
  </div>}>
    <div className="grid gap-4">
      {changed ? <ChangedMinorNotice minor={minor} /> : null}
      <p className="text-sm text-muted">{t`Use this when the guardian signed the current consent text on paper or in front of you.`}</p>
      <Field label={t`Guardian's full name as signed`} error={errors.on("signed_name")}><input className="desk-input" value={name} onChange={(event) => setName(event.target.value)} /></Field>
      <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" className="h-5 w-5 accent-accent" checked={accepted} onChange={(event) => setAccepted(event.target.checked)} />
        {t`The guardian read and accepted the current consent text`}</label>
      {errors.general && !changed ? <ErrorText message={errors.general}
        onRetry={save.error && isRetryable(save.error) ? () => save.mutate() : undefined} /> : null}
    </div>
  </Modal>;
}
