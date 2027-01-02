import { t } from "@lingui/core/macro";
import { Field, SettingsSection } from "../../components/ui";
import { CustomFormBuilder } from "../forms/CustomFormBuilder";
import { pageStickyActions } from "./stickyActions";
import type { BookableSpace, BookableSpacePayload } from "./bookingsApi";
import { BoxArt } from "../../components/BoxSpinner";
import { ChangedElsewhereNote, useServerDraft } from "./useServerDraft";
import { changedSettings } from "./BookableSpaceForm";
import { NumberInput } from "../../components/ui/NumberInput";

/** A resource grantee holding `edit_details` changes only the descriptive fields of a space. */
export function BookingDetailsEditor({ space, pending, onSubmit }: {
  space: BookableSpace; pending: boolean; onSubmit: (values: Partial<BookableSpacePayload>) => void;
}) {
  const server = { name: space.name, description: space.description, location: space.location, capacity: space.capacity,
    kind: space.kind, custom_form: space.custom_form };
  const { values, setValues, changedElsewhere } = useServerDraft(server, space.updated_at, server);
  const { name, description, location, capacity, kind, custom_form: form } = values;
  const set = (patch: Partial<typeof server>) => setValues((current) => ({ ...current, ...patch }));
  const changes = changedSettings(values, server);
  return <form className="grid gap-6" onSubmit={(event) => { event.preventDefault(); onSubmit(changes); }}>
   <fieldset className="grid min-w-0 gap-6" disabled={pending || !space.is_active}>
    <SettingsSection title={t`Space details`}>
      <div className="grid gap-4 py-5 sm:grid-cols-2">
        <Field label={t`Name`}><input className="desk-input w-full" required maxLength={200} value={name} onChange={(event) => set({ name: event.target.value })} /></Field>
        <Field label={t`Type`}><select className="desk-input w-full" value={kind} onChange={(event) => set({ kind: event.target.value as BookableSpace["kind"] })}>
          <option value="dev_room">{t`Development room`}</option><option value="bench">{t`Bench`}</option><option value="meeting">{t`Meeting room`}</option><option value="other">{t`Other`}</option>
          {space.kind === "machine" ? <option value="machine">{t`Machine time`}</option> : null}
        </select></Field>
        <Field label={t`Description`} className="sm:col-span-2"><textarea className="desk-input min-h-24 w-full" value={description} onChange={(event) => set({ description: event.target.value })} /></Field>
        <Field label={t`Location`}><input className="desk-input w-full" maxLength={255} value={location} onChange={(event) => set({ location: event.target.value })} /></Field>
        <Field label={t`Capacity`} hint={t`Use 0 when no capacity is published.`}><NumberInput className="desk-input w-full" min={0} value={capacity} onChange={next => set({ capacity: next })} /></Field>
      </div>
    </SettingsSection>
   </fieldset>
    <CustomFormBuilder value={form} onChange={(custom_form) => set({ custom_form })} disabled={pending || !space.is_active} />
    <ChangedElsewhereNote show={changedElsewhere && !pending} />
    <div className={pageStickyActions}>
      <button className="desk-button-primary" type="submit" disabled={pending || !space.is_active || !Object.keys(changes).length}>{pending ? <><BoxArt size={16} mono />{t`Saving...`}</> : t`Save details`}</button>
    </div>
  </form>;
}
