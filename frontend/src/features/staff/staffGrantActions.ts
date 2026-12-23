import { ph, t } from "@lingui/core/macro";

import type { Action } from "../../components/ui";

type GrantPerson = { user: number; user_name?: string };

/** The person behind a staff grant, for the middle of a sentence. The number tells two people of one name apart. */
export function staffGrantName(grant: GrantPerson) {
  return grant.user_name ? t`${ph({ name: grant.user_name })} (account #${ph({ user: grant.user })})` : t`account #${ph({ user: grant.user })}`;
}

export function staffGrantTitle(grant: GrantPerson) {
  return grant.user_name ? staffGrantName(grant) : t`Account #${ph({ user: grant.user })}`;
}

/** screens-01a F7: revoking someone's access asks first and names them. */
export function revokeGrantAction(grant: GrantPerson, disabled: boolean, onClick: () => void): Action {
  const label = t`Revoke ${ph({ name: staffGrantName(grant) })}`;
  return { label, tone: "danger", disabled, onClick, confirm: { title: `${label}?`,
    message: t`They lose this access straight away, also at the door. Invite them again to undo this.`, confirmLabel: t`Revoke` } };
}

export function revokeInviteAction(id: number, disabled: boolean, onClick: () => void): Action {
  const label = t`Revoke invitation #${ph({ id })}`;
  return { label, tone: "danger", disabled, onClick, confirm: { title: `${label}?`,
    message: t`The invitation link stops working. You can send a new invitation later.`, confirmLabel: t`Revoke` } };
}
