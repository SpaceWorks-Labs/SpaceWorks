import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";

import { StructuredApiError } from "../../../lib/api/errors";
import { formatMoney } from "../../../lib/money";

type RefundPlace = { seat_id: number; number: number; ticket: string; status: "unclaimed" | "claimed" | "void";
  attendee: string; price: string; returned: string; waiting?: string };

const PLACE_STATUS = (): Record<RefundPlace["status"], string> => ({
  unclaimed: t`Not claimed yet`, claimed: t`Claimed`, void: t`Void` });

/** A part refund of a ticket order: the server refuses once with the places to choose from (decision 2265). */
export function useRefundPlaces() {
  const [places, setPlaces] = useState<RefundPlace[]>([]);
  const [chosen, setChosen] = useState<number[]>([]);
  const [none, setNone] = useState(false);
  return {
    places, chosen, none,
    /** Call with every refusal; other errors leave the choice as it is. */
    ask(error: unknown) {
      if (error instanceof StructuredApiError && error.code === "refund_place_required" && Array.isArray(error.body.places)) {
        setPlaces(error.body.places as RefundPlace[]);
      }
    },
    toggle(seatId: number) {
      setNone(false);
      setChosen(now => now.includes(seatId) ? now.filter(id => id !== seatId) : [...now, seatId]);
    },
    toggleNone() { setChosen([]); setNone(now => !now); },
    /** The answer for the request body: nothing until staff were asked and answered. */
    body: chosen.length || none ? { seat_ids: chosen } : {},
  };
}

export function RefundPlaces({ state, currency, disabled }: {
  state: ReturnType<typeof useRefundPlaces>; currency: string; disabled?: boolean;
}) {
  const group = useRef<HTMLFieldSetElement>(null);
  const asked = state.places.length > 0;
  useEffect(() => { if (asked) group.current?.focus(); }, [asked]);
  if (!asked) return null;
  return <fieldset ref={group} tabIndex={-1} disabled={disabled} className="grid gap-1 rounded-card border border-line p-3" aria-describedby="refund-places-why">
    <legend className="px-1 font-semibold text-ink">{t`Which place is this money for?`}</legend>
    <p id="refund-places-why" className="text-sm text-muted">{state.places.length === 1
      ? t`This order holds more than a ticket. Choose the place only if the money is for its ticket.`
      : t`This order has several places. Only the places you choose count as paid back; the others stay as they are.`}</p>
    {state.places.map(place => <label key={place.seat_id} className="flex min-h-11 items-center gap-2 text-sm">
      <input className="h-4 w-4 shrink-0" type="checkbox" checked={state.chosen.includes(place.seat_id)} onChange={() => state.toggle(place.seat_id)} />
      <span className="min-w-0 break-words">
        {t`Place ${ph({ number: place.number })}: ${ph({ ticket: place.ticket })}, ${ph({ price: formatMoney(place.price, currency) })}`}
        <span className="block text-muted">{[place.attendee || t`No email yet`, PLACE_STATUS()[place.status],
          ...(Number(place.returned) > 0 ? [t`${ph({ returned: formatMoney(place.returned, currency) })} already returned`] : []),
          ...(Number(place.waiting) > 0 ? [t`${ph({ waiting: formatMoney(place.waiting ?? "0", currency) })} waits for a decision`] : [])].join(" · ")}</span>
      </span>
    </label>)}
    <label className="flex min-h-11 items-center gap-2 text-sm">
      <input className="h-4 w-4 shrink-0" type="checkbox" checked={state.none} onChange={() => state.toggleNone()} />
      {t`For none of them, for example an add-on`}
    </label>
  </fieldset>;
}

/** Decision 2265: what a refund of a ticket order means for a place nobody has taken yet. */
export const untakenPlaceNote = () => t`A place that nobody has taken yet can no longer be taken once its money went back. After a part refund it stays open. To free one place, open the order in the event and give that place back.`;
