import { t } from "@lingui/core/macro";

import { MemberSelect } from "../MemberPicker";

/** Pick a member of the space for a machine, from the same candidate list manual usage uses. */
export function SessionMemberSelect({ machineId, value, onChange, label = t`Member`, anyLabel }: {
  machineId: number; value: string; onChange: (value: string) => void; label?: string;
  /** As a list filter: the empty choice means "everyone" and nothing is required. */
  anyLabel?: string;
}) {
  return <div className="grid gap-2 sm:grid-cols-2">
    <MemberSelect machineId={machineId} value={value} onChange={onChange} label={label} findLabel={t`Find member`} emptyLabel={anyLabel ?? t`Choose a member`} required={!anyLabel} />
  </div>;
}
