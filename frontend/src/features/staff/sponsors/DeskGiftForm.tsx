import { t } from "@lingui/core/macro";
import { DateBox } from "../../../components/ui/DateBox";
import { instantOrText } from "../../../lib/format";
import { NumberTextInput } from "../../../components/ui/NumberTextInput";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { Field, Modal } from "../../../components/ui";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { fieldErrors } from "../../../lib/api/errors";
import { SETTLEMENT_METHODS } from "../paymentsApi";
import { donationStaffApi, invalidateFundraising, type DeskGiftInput, type StaffCampaign } from "./staffDonationsApi";
import { fundraisingError } from "./staffSponsorsApi";
import { BoxArt } from "../../../components/BoxSpinner";
import { sendOnce } from "../eventProgramme/useOperationId";
const now = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16);

/** A gift handed over in person: the charge and its offline receipt in one go (maker-checker still applies). */
export function DeskGiftForm({ makerspaceId, campaigns, taxOn, onClose }: {
  makerspaceId: number; campaigns: StaffCampaign[]; taxOn: boolean; onClose: () => void;
}) {
  const client = useQueryClient();
  const [form, setForm] = useState<DeskGiftInput>({ amount: "", donor_name: "", donor_email: "", campaign: null, note: "",
    wants_tax_receipt: false, donor_pan: "", donor_address: "", settlement: { method: "cash", reference: "", received_at: now() } });
  const [openedAt] = useState(form.settlement.received_at);
  const [waiting, setWaiting] = useState(false);
  const save = useMutation({
    // money-once: a lost answer keeps the key. The time the form filled in itself is no difference: the same gift typed
    // again a minute later is sent with the time of the first try.
    mutationFn: () => {
      const typed = form.settlement.received_at === openedAt ? "" : form.settlement.received_at;
      return sendOnce(`desk-gift:${makerspaceId}`, { ...form, settlement: { ...form.settlement, received_at: typed } },
        (key, body) => donationStaffApi.recordDesk(makerspaceId, body, key),
        async () => ({ ...form, settlement: { ...form.settlement, received_at: instantOrText(form.settlement.received_at) } }));
    },
    onError: () => invalidateFundraising(client, makerspaceId), // a lost answer may have been saved
    onSuccess: gift => {
      invalidateFundraising(client, makerspaceId);
      if (gift?.awaiting_confirmation) setWaiting(true);  // recorded, but not received until a second person agrees
      else onClose();
    },
  });
  const set = (patch: Partial<DeskGiftInput>) => setForm(current => ({ ...current, ...patch }));
  const settle = (patch: Partial<DeskGiftInput["settlement"]>) => set({ settlement: { ...form.settlement, ...patch } });
  // UX-8.3: a 400 names its field; the message sits on that field and the form keeps every value.
  const problems = fieldErrors(save.error);
  const general = save.error && !["amount", "donor_name", "donor_email", "donor_pan", "donor_address", "campaign"].some(key => problems[key])
    ? fundraisingError(save.error) : "";
  if (waiting) return <Modal open onClose={onClose} title={t`Record a gift received in person`}>
    <div className="grid gap-3">
      <LiveStatus>{t({ id: "fundraising.gift.awaitingDone", message: "Waiting for a second person to confirm. The gift counts as received once they do." })}</LiveStatus>
      <button type="button" className="desk-button justify-self-end" onClick={onClose}>{t({ id: "fundraising.gift.awaitingClose", message: "Close" })}</button>
    </div>
  </Modal>;
  return <Modal open onClose={onClose} title={t`Record a gift received in person`}>
    <form className="grid gap-3" onSubmit={event => { event.preventDefault(); save.mutate(); }}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t`Amount`} error={problems.amount}><NumberTextInput money className="desk-input tabular-nums" required value={form.amount} onChange={text => set({ amount: text })} /></Field>
        <Field label={t`Goes to`}><select className="desk-input" value={form.campaign ?? ""}
          onChange={event => set({ campaign: event.target.value ? Number(event.target.value) : null })}>
          <option value="">{t`General donation`}</option>
          {campaigns.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select></Field>
        <Field label={t`Giver's name`} error={problems.donor_name}><input className="desk-input" required maxLength={200} value={form.donor_name}
          onChange={event => set({ donor_name: event.target.value })} /></Field>
        <Field label={t`Giver's email (optional)`} error={problems.donor_email}><input className="desk-input" type="email" value={form.donor_email}
          onChange={event => set({ donor_email: event.target.value })} /></Field>
        <Field label={t`Method`}><select className="desk-input" value={form.settlement.method}
          onChange={event => settle({ method: event.target.value })}>
          {SETTLEMENT_METHODS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></Field>
        <Field label={t`Received`}><DateBox className="desk-input" type="datetime-local" required value={form.settlement.received_at}
          onChange={event => settle({ received_at: event.target.value })} /></Field>
      </div>
      <Field label={t`Reference (optional)`}><input className="desk-input" maxLength={64} value={form.settlement.reference}
        onChange={event => settle({ reference: event.target.value })} /></Field>
      <Field label={t`Note (optional)`}><input className="desk-input" maxLength={500} value={form.note}
        onChange={event => set({ note: event.target.value })} /></Field>
      {taxOn ? <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={form.wants_tax_receipt}
        onChange={event => set({ wants_tax_receipt: event.target.checked })} />{t`Issue a tax receipt`}</label> : null}
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={Boolean(form.recognize_publicly)}
        onChange={event => set({ recognize_publicly: event.target.checked })} />{t`The giver agreed to be named on the campaign page`}</label>
      {form.wants_tax_receipt ? <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t`Giver's PAN (India 80G only)`} hint={t`Stored encrypted.`} error={problems.donor_pan}><input className="desk-input uppercase" maxLength={12}
          autoComplete="off" value={form.donor_pan} onChange={event => set({ donor_pan: event.target.value })} /></Field>
        <Field label={t`Giver's postal address`} error={problems.donor_address}><input className="desk-input" maxLength={500} value={form.donor_address}
          onChange={event => set({ donor_address: event.target.value })} /></Field>
      </div> : null}
      {general ? <p role="alert" className="text-sm text-danger">{general}</p> : null}
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="desk-button-ghost" onClick={onClose}>{t`Cancel`}</button>
        <button type="submit" className="desk-button" disabled={save.isPending}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Record gift`}</button>
      </div>
    </form>
  </Modal>;
}
