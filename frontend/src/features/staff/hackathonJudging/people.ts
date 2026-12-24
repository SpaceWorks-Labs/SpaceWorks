import { ph, t } from "@lingui/core/macro";
import type { DepositRow, MissingTeamChargeRead, OutcomeRead, PayoutRead, PrizePayableAwardRead, PrizeShareRow, StaffClaimRow } from '../../../generated/api';

/** The names the server adds beside the ids. Empty when this viewer may not be shown the person. */
type Named = { member_name?: string };
export type NamedShare = PrizeShareRow & Named;
export type TeamPerson = { member_id: number; member_name?: string };
export type PayableAward = Omit<PrizePayableAwardRead, 'shares'> & { shares: NamedShare[]; members?: TeamPerson[] };
export type NamedClaim = StaffClaimRow & Named & { prize_name?: string };
export type NamedOutcome = OutcomeRead & Named & { prize_name?: string };
export type NamedPayout = PayoutRead & { recipient_name?: string };
export type NamedDeposit = DepositRow & Named;
export type NamedCharge = MissingTeamChargeRead & { leader_name?: string };

export const personName = (name: string | undefined, id: number | null | undefined) =>
  name || (id ? t`Member ${ph({ memberId: id })} (name not shown)` : t`Account removed`);
