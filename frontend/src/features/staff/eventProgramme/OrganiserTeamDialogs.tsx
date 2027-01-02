import { ph, t } from "@lingui/core/macro";
import { useState, type ReactNode } from 'react';
import { ErrorText, Field, Modal } from '../../../components/ui';
import { TeamPicker } from '../eventPickers';
import type { PickerOption } from '../AsyncSearchPicker';
import { commandErrorText } from '../../events/programmeCommandErrors';
import { useOrganiserTeamMembers, type OrganiserTeam } from './organiserTeamApi';
import { LogoLoader } from '../../../components/LogoLoader';

function Footer({ pending, disabled, label, onCancel, onConfirm }: { pending: boolean; disabled: boolean; label: string; onCancel: () => void; onConfirm: () => void }) {
  return <div className="desk-actions flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
    <button type="button" className="desk-button w-full sm:w-auto" disabled={pending} onClick={onCancel}>{t`Cancel`}</button>
    <button type="button" className="desk-button-primary w-full sm:w-auto" disabled={pending || disabled} onClick={onConfirm}>{label}</button>
  </div>;
}

function Body({ children, error }: { children: ReactNode; error: unknown }) {
  return <div className="grid gap-4">{children}{error ? <ErrorText message={commandErrorText(error)} /> : null}</div>;
}

/** Organiser rename: skips the leader and the forming rule, never the one-name-per-event rule. */
export function RenameTeamDialog({ team, pending, error, onCancel, onSave }: { team: OrganiserTeam; pending: boolean; error: unknown;
  onCancel: () => void; onSave: (name: string) => void }) {
  const [name, setName] = useState(team.name);
  const valid = name.trim() && name.trim() !== team.name;
  return <Modal open onClose={() => !pending && onCancel()} title={t`Rename ${ph({ teamName: team.name })}`}
    footer={<Footer pending={pending} disabled={!valid} label={pending ? t`Saving…` : t`Rename team`} onCancel={onCancel} onConfirm={() => onSave(name.trim())} />}>
    <Body error={error}><Field label={t`Team name`} hint={t`Each team in this event needs its own name.`}>
      <input className="desk-input min-h-11" maxLength={100} value={name} onChange={e => setName(e.target.value)} autoComplete="off" /></Field></Body>
  </Modal>;
}

/** C6 move: one active member to another open team of this event; the target's maximum size still applies. */
export function MoveMemberDialog({ eventId, team, pending, error, onCancel, onMove }: { eventId: number; team: OrganiserTeam;
  pending: boolean; error: unknown; onCancel: () => void; onMove: (memberId: number, target: { id: number; name: string }) => void }) {
  const members = useOrganiserTeamMembers(eventId, team.id);
  const [member, setMember] = useState(''); const [target, setTarget] = useState<PickerOption | null>(null);
  const label = (row: { member_id: number; display_name: string; is_leader: boolean }) => {
    const name = row.display_name || t`Member ${ph({ memberId: row.member_id })}`;
    return row.is_leader ? t`${name} (leader)` : name;
  };
  return <Modal open onClose={() => !pending && onCancel()} title={t`Move a member of ${ph({ teamName: team.name })}`}
    footer={<Footer pending={pending} disabled={!member || !target} label={pending ? t`Moving…` : t`Move member`} onCancel={onCancel}
      onConfirm={() => target && onMove(Number(member), { id: target.id, name: target.label })} />}>
    <Body error={error ?? members.error}>
      {members.isLoading ? <LogoLoader label={t`Loading the roster…`} size={48} className="min-h-16 py-3" /> : null}
      <Field label={t`Member`}><select className="desk-input min-h-11" value={member} onChange={e => setMember(e.target.value)}>
        <option value="">{t`Choose a member`}</option>
        {(members.data?.members ?? []).map(row => <option key={row.member_id} value={row.member_id}>{label(row)}</option>)}</select></Field>
      <TeamPicker eventId={eventId} label={t`Move to`} helper={t`Only teams still forming are listed.`} state="forming" exclude={team.id} value={target} onChange={setTarget} />
      <p className="text-xs text-muted">{t`If the leader moves, the longest-standing member who stays becomes leader. The moved member is notified.`}</p>
    </Body>
  </Modal>;
}
