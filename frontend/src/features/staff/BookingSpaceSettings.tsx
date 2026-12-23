import { ItemEligibility } from "./eligibility/ItemEligibility";
import { t } from "@lingui/core/macro";
import { useState } from "react";
import { BookableSpaceForm, valuesForSpace } from "./BookableSpaceForm";
import { BookingCloneControl } from "./BookingCloneControl";
import { BookingDetailsEditor } from "./BookingDetailsEditor";
import { BookingStaffAccess } from "./BookingStaffAccess";
import { BookingSpaceImage } from "./BookingSpaceImage";
import { PriceOverrideCard } from "./pricing/PriceOverrideCard";
import { usePriceDropCheck } from "./priceDrop/usePriceDropCheck";
import type { bookingAccess } from "./bookingStaffPermissions";
import type { BookableSpace, BookableSpacePayload, useUpdateBookableSpace } from "./bookingsApi";

/** The Settings tab of one bookable space, narrowed to what this actor may change.
 *
 * A space manager edits every setting, clones the resource and grants staff access; a grantee holding
 * `edit_details` edits the descriptive fields only; anyone else sees the description read-only.
 */
export function BookingSpaceSettings({ makerspaceId, space, access, update }: {
  makerspaceId: number; space: BookableSpace;
  access: ReturnType<typeof bookingAccess>; update: ReturnType<typeof useUpdateBookableSpace>;
}) {
  const error = update.error ? update.error instanceof Error ? update.error.message : "Something went wrong." : undefined;
  // Lane L24: a cheaper room may owe paid upcoming bookings a refund.
  const drop = usePriceDropCheck(makerspaceId);
  // Remounts the form with the saved values; any other change of the record is merged into the draft (screens-01a F4).
  const [saves, setSaves] = useState(0);
  const save = (payload: Partial<BookableSpacePayload>) => update.mutate(payload, { onSuccess: () => setSaves((count) => count + 1) });
  const saveSettings = async (payload: BookableSpacePayload) => {
    const cheaper = payload.payment_amount !== undefined && Number(payload.payment_amount) < Number(space.payment_amount);
    if (cheaper && !(await drop.check(`/admin/spaces/${space.id}/`, "PATCH", payload))) return;
    save(payload);
  };
  return <div className="grid gap-6">
    {access.manager ? <BookableSpaceForm makerspaceId={makerspaceId} mode="settings" key={saves} version={space.updated_at} initialValues={valuesForSpace(space)}
      onSubmit={payload => { void saveSettings(payload); }} pending={update.isPending || drop.checking}
      error={error} submitLabel={t`Save changes`} disabled={!space.is_active} />
      : access.edit ? <BookingDetailsEditor key={saves} space={space} pending={update.isPending} onSubmit={save} />
      : <p className="whitespace-pre-wrap text-sm text-muted">{space.description || t`Use your assigned resource permissions.`}</p>}
    {!space.is_active ? <p className="text-sm text-muted">{t`This space is inactive and read-only.`}</p> : null}
    {access.manager ? <ItemEligibility makerspaceId={makerspaceId} area="booking" itemKey={`room:${space.id}`} /> : null}
    {access.manager || access.edit ? <BookingSpaceImage makerspaceId={makerspaceId} space={space} /> : null}
    {access.manager ? <PriceOverrideCard makerspaceId={makerspaceId} targetType="bookable_space" targetId={space.id} /> : null}
    {access.manager && space.clone_enabled ? <BookingCloneControl space={space} /> : null}
    {access.manager && space.staff_grants_enabled ? <BookingStaffAccess target={{ id: space.id }} /> : null}
    {drop.dialog}
  </div>;
}
