import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { StructuredApiError } from "../../../lib/api";
import { claimOwnSeat, seatRequirements, type SeatRequirements } from "./ticketingApi";
import { useTransferRequirements } from "./useTransferRequirements";

const asksSomething = (need: SeatRequirements) => Boolean(need.host_waiver)
  || (Array.isArray(need.custom_form) ? need.custom_form.length > 0 : Boolean(need.custom_form));

/** The buyer takes their own seat (decision 2246): straight away when nothing is asked, else after
 * the host waiver and the event's questions. */
export function useOwnSeatClaim(makerspaceId: number, orderId: number, onStart: () => void, onClaimed: () => void) {
  const [asked, setAsked] = useState<{ seatId: number; need: SeatRequirements } | null>(null);
  const mutation = useMutation({
    onMutate: onStart,
    mutationFn: async ({ seatId, body }: { seatId: number; body?: object }) => {
      if (!body) {
        const need = await seatRequirements(makerspaceId, orderId, seatId);
        if (asksSomething(need)) {
          setAsked({ seatId, need });
          return null;
        }
      }
      return claimOwnSeat(makerspaceId, orderId, seatId, body);
    },
    onSuccess: (result) => { if (result) { setAsked(null); onClaimed(); } },
    // A waiver published since the form opened must be shown before it can be accepted.
    onError: async (error, { seatId }) => {
      if (error instanceof StructuredApiError && error.code === "host_waiver_required") {
        setAsked({ seatId, need: await seatRequirements(makerspaceId, orderId, seatId) });
      }
    },
  });
  const requirements = useTransferRequirements(asked ? { email_matches: true, ...asked.need } : undefined, mutation.error);
  const claim = {
    error: mutation.error, isPending: mutation.isPending, isSuccess: mutation.isSuccess && Boolean(mutation.data),
    mutate: (seatId: number) => mutation.mutate({ seatId }),
  };
  const form = asked ? <form className="grid gap-3" onSubmit={(event) => {
    event.preventDefault();
    const body = requirements.body();
    if (body) mutation.mutate({ seatId: asked.seatId, body });
  }}>
    {requirements.fields}
    <button type="submit" className="desk-button min-h-11 justify-self-start" disabled={mutation.isPending}>{t`Claim my place`}</button>
  </form> : null;
  return { claim, form };
}
