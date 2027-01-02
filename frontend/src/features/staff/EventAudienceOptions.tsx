import { t } from "@lingui/core/macro";
import { useContext } from "react";
import { QueryClientContext } from "@tanstack/react-query";
import { readStoredMakerspace } from "./staffTabs";

type Audience = "members" | "accounts" | "invite" | "participating_organizations";
type SpaceFlags = { id: number; enabled_modules?: string[] };

/** One wording for who may register, shared by events, series and the space default. */
export const audienceLabels = (): Record<Audience, string> => ({
  accounts: t`Anyone with an account`,
  members: t`Our members`,
  participating_organizations: t`Selected organizations`,
  invite: t`Invite only`,
});

/** Decision 2150: is the membership module on in the console's space? Read from the session's cached
 * makerspace list (never fetched here); unknown answers true, and the server refuses `members` anyway. */
export function useStaffMembershipOn(makerspaceId?: number) {
  const spaces = useContext(QueryClientContext)?.getQueryData<SpaceFlags[]>(["staff", "makerspaces"]);
  const id = makerspaceId ?? readStoredMakerspace() ?? undefined;
  const space = Array.isArray(spaces) ? spaces.find(row => row.id === id) : undefined;
  return space ? (space.enabled_modules ?? []).includes("membership") : true;
}

export function AudienceOptions({ value, organizationAudienceEnabled }: { value?: string | null; organizationAudienceEnabled: boolean }) {
  // Without the membership module nobody can register as a member, so "Our members" is not offered
  // (a stored legacy value still shows, disabled, until it is changed).
  const membershipOn = useStaffMembershipOn();
  return <>
    <option value="accounts">{audienceLabels().accounts}</option>
    {membershipOn || value === "members"
      ? <option value="members" disabled={!membershipOn}>{audienceLabels().members}</option> : null}
    {organizationAudienceEnabled || value === "participating_organizations"
      ? <option value="participating_organizations" disabled={!organizationAudienceEnabled}>{audienceLabels().participating_organizations}</option> : null}
    <option value="invite">{audienceLabels().invite}</option>
  </>;
}
