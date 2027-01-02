import { t } from "@lingui/core/macro";

import { opsStatusLabel } from "../../opsPresentation";
import type { ReissueReason } from "./types";

export const reissueReasonLabels = (): Record<ReissueReason, string> => ({ lost: t`Lost`, stolen: t`Stolen`, damaged: t`Damaged`, renewed: t`Renewed` });

/** Why a member or staff card was revoked. Both servers keep a code (`STAFF_REVOKE_REASONS`, `member_card_services`); one map words them. */
const revokeReasonLabels = (): Record<string, string> => ({
  left: t`Left the team`, lost: t`Lost`, stolen: t`Stolen`, damaged: t`Damaged`, renewed: t`Renewed`, revoked: t`Revoked by staff`, other: t`Other reason`,
  membership_revoked: t`Membership ended`, staff_access_ended: t`Staff access ended`, roles_changed: t`Staff roles changed`,
  access_revocation_retry: t`Staff access ended`, account_restricted: t`Account restricted`,
});
export const revokeReasonLabel = (code: string) => revokeReasonLabels()[code] ?? opsStatusLabel(code);
