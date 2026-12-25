import { ph, plural, t } from "@lingui/core/macro";
import { Card, DateChip, StatusPill } from "../../components/ui";
import type { EventFormValues } from "./EventFormFields";
import type { SeriesFormValues } from "./EventSeriesForm";
import { formWall } from "../events/clockChange";
import { useStaffChargesOn } from "./useStaffChargesOn";
import { formatPrice } from "../../lib/money";

/** `currency` is the space's default currency (the one `payment_amount` is charged in, as every staff event row
 *  carries it); without it the price shows as a bare amount. */
export function EventCreatePreview({ values, currency }: { values: EventFormValues | SeriesFormValues; currency?: string }) {
  const chargesOn = useStaffChargesOn("events"); // #184: no price in a free domain
  const capacity = values.capacity;
  // r3 F5: an emptied capacity box (NaN) is not "unlimited"; the places line waits for a number.
  const places = Number.isNaN(Number(capacity)) ? null : capacity ? plural(ph({ placeCount: Number(capacity) }), { one: "# place", other: "# places" }) : t`Unlimited places`;
  const price = currency ? formatPrice(values.payment_amount, currency) : Number(values.payment_amount) === 0 ? t`Free` : values.payment_amount;
  const date = "starts_at" in values ? formWall(values.starts_at, values.timezone_name) : values.dtstart_local_date;
  return <Card>
    <div className="flex items-start gap-4">{date ? <DateChip date={date} draft /> : null}<div className="min-w-0"><StatusPill label={t`Draft`} tone="neutral" /><h2 className="title-panel mt-3 break-words">{values.title || t`Your event title`}</h2></div></div>
    <p className="mt-4 text-sm text-muted">{values.location || t`Location to be confirmed`}</p>
    {values.description ? <p className="mt-4 whitespace-pre-wrap text-sm">{values.description}</p> : null}
    {places || chargesOn ? <p className="mt-4 text-sm">{[places, chargesOn ? price : null].filter(Boolean).join(" · ")}</p> : null}
    <p className="mt-4 text-xs text-muted">{values.is_public ? t`This event will appear on your public events page after publishing.` : t`This event stays private after publishing.`}</p>
  </Card>;
}
