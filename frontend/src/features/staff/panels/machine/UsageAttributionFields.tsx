import { t } from "@lingui/core/macro";

import { DateBox } from "../../../../components/ui/DateBox";
import { MemberSelect } from "./MemberPicker";

export function UsageAttributionFields({ machineId, member, startedAt, onChange }: {
  machineId: number;
  member: string;
  startedAt: string;
  onChange: (value: { member?: string; started_at?: string }) => void;
}) {
  return <>
    <MemberSelect machineId={machineId} value={member} onChange={value => onChange({ member: value })}
      label={t`Member (optional)`} findLabel={t`Find member (optional)`} emptyLabel={t`Unattributed`} />
    <label className="eyebrow grid gap-1">{t`Started at (optional, local time)`}<DateBox className="desk-input" type="datetime-local" value={startedAt} onChange={event => onChange({ started_at: event.target.value })} />
    </label>
  </>;
}
