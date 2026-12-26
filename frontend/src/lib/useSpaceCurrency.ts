import { useQuery } from "@tanstack/react-query";
import type { MakerspaceProfile } from "../generated/api";
import { staffRequest } from "./api";

/**
 * The space's own currency: what a blank currency means, and the one its stored amounts are in (line-web-04b r5 F2,
 * F4). It comes from the space profile, which the Space Manager who edits these prices can read, under the profile
 * screen's own query key so both share one request. `currency` stays undefined until it is known; an amount is never
 * read in a guessed currency.
 */
export function useSpaceCurrency(makerspaceId: number, enabled = true) {
  const profile = useQuery({
    queryKey: ["makerspace-profile", makerspaceId],
    queryFn: () => staffRequest<Pick<MakerspaceProfile, "default_currency">>(`/admin/makerspace/${makerspaceId}/profile`),
    enabled,
  });
  return { currency: profile.data?.default_currency?.toUpperCase(), profile };
}
