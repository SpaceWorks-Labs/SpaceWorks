import { ph, t } from "@lingui/core/macro";
import { DangerZone, SettingsRow, SettingsSection, SettingsActions, StatCard } from "../../../../components/ui";
import { PublicMachineDisclosure } from "./PublicMachineDisclosure";
import { useContext, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import {
  machineKeys,
  machineImageEndpoint,
  retireMachine,
  unretireMachine,
  updateMachine,
  type Machine,
  type MachineStatus,
} from "../../machinesApi";
import { useMachineStatus } from "./useMachineStatus";
import { machineStatusLabel } from "./machineStatusLabel";
import { ImageUploader } from "../../ImageUploader";
import { MachinePublicSettings } from "../MachinePublicSettings";
import { PriceOverrideCard } from "../../pricing/PriceOverrideCard";
import { machineRefusalText } from "../../machineRefusals";
import { BoxArt } from "../../../../components/BoxSpinner";
import { DateBox } from "../../../../components/ui/DateBox";
import { knownZone, typedInstant } from "../../../../lib/format";
import { StaffListContext } from "../../StaffListContext";

const MACHINE_STATUSES: MachineStatus[] = ["idle", "running", "reserved", "maintenance", "offline"];
type MachineForm = Pick<Machine, "name" | "location" | "notes" | "firmware_version" | "camera_feed_url">;

export function OverviewTab({ machine, makerspaceId, canManageMachines, canEdit, canOperate, canRetire, canUnretire, publicDetailsEnabled = false }: {
  publicDetailsEnabled?: boolean;
  machine: Machine;
  makerspaceId: number;
  canManageMachines: boolean;
  canEdit: boolean;
  canOperate: boolean;
  canRetire: boolean;
  canUnretire: boolean;
}) {
  const queryClient = useQueryClient();
  // Only what was typed is held here. The machine is read again after a photo, a status change or a focus, and a copy
  // of the whole record would then wipe the notes someone is writing (screens-02b F3).
  const [draft, setDraft] = useState<Partial<MachineForm>>({});
  const form: MachineForm = { name: machine.name, location: machine.location, notes: machine.notes,
    firmware_version: machine.firmware_version, camera_feed_url: machine.camera_feed_url, ...draft };
  const changed = (Object.keys(draft) as (keyof MachineForm)[]).some(key => draft[key] !== machine[key]);
  const [statusDraft, setStatus] = useState<MachineStatus | null>(null);
  const status = statusDraft ?? machine.status;

  const refreshMachine = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: machineKeys.detail(machine.id) }),
      queryClient.invalidateQueries({ queryKey: machineKeys.list(makerspaceId) }),
    ]);
  };
  const save = useMutation({
    mutationFn: (_sent: Partial<MachineForm>) => updateMachine(machine.id, {
      name: form.name.trim(),
      location: form.location.trim(),
      notes: form.notes.trim(),
      firmware_version: form.firmware_version.trim(),
      camera_feed_url: form.camera_feed_url.trim(),
    }),
    onSuccess: async (_machine, sent) => { await refreshMachine(); setDraft(current => current === sent ? {} : current); },
  });
  // Going down for maintenance or offline opens a downtime period; its reason and expected-back time ride along.
  const [downReason, setDownReason] = useState("");
  const [downBack, setDownBack] = useState("");
  // Typed on the space's clock, as in the downtime panel (space-clock-r2 F1).
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  const goingDown = status === "maintenance" || status === "offline";
  const setStatusMutation = useMachineStatus(machine.id, makerspaceId, status, goingDown
    ? { reason: downReason.trim() || undefined, expected_back_at: typedInstant(downBack, spaceZone) ?? undefined } : undefined);
  const lifecycle = useMutation({
    networkMode: "always", // a machine never comes back into use later, by itself
    mutationFn: (action: "retire" | "unretire") =>
      action === "retire" ? retireMachine(machine.id) : unretireMachine(machine.id),
    onSuccess: () => Promise.all([
      refreshMachine(),
      queryClient.invalidateQueries({ queryKey: ["machine-downtime", machine.id] }),
      queryClient.invalidateQueries({ queryKey: ["machine-lockout", machine.id] }),
    ]),
  });
  const updateField = (field: keyof MachineForm, value: string) =>
    setDraft((current) => ({ ...current, [field]: value }));
  const canChangeLifecycle = machine.is_active ? canRetire : canUnretire;
  // UI-EDIT-A (FLOW-MACH decision 1131): a retired machine refuses edits (409 machine_retired), so its fields and status are
  // read-only with the reason, until it is reactivated.
  const retired = !machine.is_active;
  const editable = canEdit && !retired;

  return (
    <div className="grid gap-6">
      <StatCard label={t`Usage hours`} value={machine.usage_hours} />
      {canEdit && publicDetailsEnabled ? <PublicMachineDisclosure id={machine.id} makerspaceId={makerspaceId} fields={machine.public_fields ?? []} /> : null}
      <SettingsSection title={t`Machine details`}>
        {editable ? <SettingsRow label={t`Machine photo`}><ImageUploader endpoint={machineImageEndpoint(machine.id)} currentUrl={machine.image_url} label={t`Machine photo`} onChanged={() => { void refreshMachine(); }} /></SettingsRow> : null}
        {([['name', t`Name`], ['location', t`Location`], ['firmware_version', t`Firmware version`], ['camera_feed_url', t`Camera feed URL`]] as const).map(([key, label]) =>
          <SettingsRow key={key} label={label} htmlFor={`machine-${key}`}><input id={`machine-${key}`} className="desk-input w-full" type={key === 'camera_feed_url' ? 'url' : 'text'} value={form[key]} disabled={!editable} onChange={event => updateField(key, event.target.value)} /></SettingsRow>)}
        <SettingsRow label={t`Notes`} htmlFor="machine-notes"><textarea id="machine-notes" className="desk-input min-h-24 w-full" value={form.notes} disabled={!editable} onChange={event => updateField('notes', event.target.value)} /></SettingsRow>
      </SettingsSection>
      {retired && canEdit ? <p className="text-sm text-muted">{t`This machine is retired, so its details and status are read-only. Reactivate it to change them.`}</p> : null}
      {editable && (changed || save.isPending) ? <SettingsActions onDiscard={() => { setDraft({}); save.reset(); }}
        onSave={() => save.mutate(draft)} pending={save.isPending} disabled={!form.name.trim()} /> : null}
      {save.error instanceof Error ? <p role="alert" className="text-sm text-danger">{machineRefusalText(save.error)}</p> : null}
      {/* A form, so the browser stops a half-typed "Expected back" too (space-clock-r6 F1). */}
      <form className="border-t border-line pt-4" onSubmit={event => { event.preventDefault();
        if (canOperate && !retired && !setStatusMutation.isPending) setStatusMutation.mutate(undefined, { onSuccess: () => { setStatus(null); setDownReason(""); setDownBack(""); } }); }}>
        <h3 className="title-section mb-3">{t`Status`}</h3>
        <div className="flex flex-col gap-2 sm:flex-row">
          <select className="desk-input flex-1" aria-label={t`Machine status`} value={status} disabled={!canOperate || retired}
            onChange={(event) => setStatus(event.target.value as MachineStatus)}>
            {MACHINE_STATUSES.map((value) => (
              <option key={value} value={value}>{machineStatusLabel(value)}</option>
            ))}
          </select>
          <button className="desk-button-primary" type="submit" disabled={!canOperate || retired || setStatusMutation.isPending}>
            {setStatusMutation.isPending ? <><BoxArt size={16} mono />{t`Setting...`}</> : t`Set status`}
          </button>

        </div>
        {goingDown && canOperate && status !== machine.status ? <div className="mt-3 grid gap-2 sm:grid-cols-2">
          <label className="eyebrow grid gap-1">{t`Reason (optional)`}<input className="desk-input" maxLength={300} value={downReason} onChange={event => setDownReason(event.target.value)} /></label>
          <label className="eyebrow grid gap-1">{spaceZone ? t`Expected back (space time, ${ph({ spaceZone })})` : t`Expected back (optional)`}<DateBox className="desk-input w-full min-w-0" type="datetime-local" value={downBack} onChange={event => setDownBack(event.target.value)} /></label>
        </div> : null}
        {setStatusMutation.error instanceof Error ? <p role="alert" className="mt-2 text-sm text-danger">{machineRefusalText(setStatusMutation.error)}</p> : null}
        {lifecycle.error instanceof Error ? <p role="alert" className="mt-2 text-sm text-danger">{machineRefusalText(lifecycle.error)}</p> : null}
      </form>
      {canManageMachines ? (
        <MachinePublicSettings machine={machine} makerspaceId={makerspaceId} />
      ) : null}
      <PriceOverrideCard makerspaceId={makerspaceId} targetType="machine" targetId={machine.id} />
      {canChangeLifecycle ? <DangerZone title={machine.is_active ? t`Retire machine` : t`Reactivate machine`}
        consequence={machine.is_active ? t`Takes this machine out of service and off the public page.` : t`Returns this machine to service.`}
        action={{ label: machine.is_active ? t`Retire` : t`Reactivate`, pending: lifecycle.isPending, onClick: () => lifecycle.mutate(machine.is_active ? "retire" : "unretire"),
          confirm: machine.is_active
            ? { title: t`Retire ${ph({ machineName: machine.name })}?`, message: t`It stops taking jobs and leaves the public page. You can reactivate it later.` }
            : { title: t`Reactivate ${ph({ machineName: machine.name })}?`, message: t`It returns to service and can take jobs again.` } }} /> : null}
    </div>
  );
}
