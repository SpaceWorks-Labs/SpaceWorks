import { ItemEligibility } from "./eligibility/ItemEligibility";
import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { BookableSpaceForm, valuesForSpace } from "./BookableSpaceForm";
import { BookingCloneControl } from "./BookingCloneControl";
import { BookingDetailsEditor } from "./BookingDetailsEditor";
import { BookingStaffAccess } from "./BookingStaffAccess";
import { BookingSpaceImage } from "./BookingSpaceImage";
import { StructuredApiError } from "../../lib/api/errors";
import { PriceOverrideCard } from "./pricing/PriceOverrideCard";
import { usePriceDropCheck } from "./priceDrop/usePriceDropCheck";
import type { bookingAccess } from "./bookingStaffPermissions";
import { bookableSpaceQuery, type BookableSpace, type BookableSpacePayload, type useUpdateBookableSpace } from "./bookingsApi";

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
  const client = useQueryClient();
  const [checking, setChecking] = useState(false);
  // screens-01a-r2 F2: a colleague may have saved the same field since this page loaded. Read the record once more; if
  // they did, the form shows its "changed elsewhere" note and the next Save is the person's own decision (null).
  const readVersion = async (payload: Partial<BookableSpacePayload>) => {
    setChecking(true);
    try {
      const latest = await client.fetchQuery({ ...bookableSpaceQuery(space.id), staleTime: 0, retry: false });
      const differs = (key: keyof BookableSpacePayload) => JSON.stringify(latest[key] ?? null) !== JSON.stringify(space[key] ?? null)
        && JSON.stringify(latest[key] ?? null) !== JSON.stringify(payload[key] ?? null);
      const clash = latest.id === space.id && latest.updated_at !== space.updated_at && (Object.keys(payload) as (keyof BookableSpacePayload)[]).some(differs);
      return clash ? null : latest.updated_at;
    } catch { return space.updated_at; // the save itself reports what is wrong
    } finally { setChecking(false); }
  };
  // The server refuses a save that is older than the record (screens-04-r3), so a change between that read and this
  // save is read and compared once more.
  const save = async (payload: Partial<BookableSpacePayload>, again = true) => {
    const version = await readVersion(payload);
    if (version === null) return;
    update.mutate({ ...payload, expected_updated_at: version }, {
      onSuccess: () => setSaves((count) => count + 1),
      onError: failure => { if (again && failure instanceof StructuredApiError && failure.code === "stale_version") { update.reset(); void save(payload, false); } },
    });
  };
  const saveSettings = async (payload: Partial<BookableSpacePayload>) => {
    const cheaper = payload.payment_amount !== undefined && Number(payload.payment_amount) < Number(space.payment_amount);
    if (cheaper && !(await drop.check(`/admin/spaces/${space.id}/`, "PATCH", payload))) return;
    await save(payload);
  };
  return <div className="grid gap-6">
    {access.manager ? <BookableSpaceForm makerspaceId={makerspaceId} mode="settings" key={saves} version={space.updated_at} initialValues={valuesForSpace(space)}
      onSubmit={payload => { void saveSettings(payload); }} pending={update.isPending || drop.checking || checking}
      error={error} submitLabel={t`Save changes`} disabled={!space.is_active} />
      : access.edit ? <BookingDetailsEditor key={saves} space={space} pending={update.isPending || checking} onSubmit={payload => { void save(payload); }} />
      : <p className="whitespace-pre-wrap text-sm text-muted">{space.description || t`Use your assigned resource permissions.`}</p>}
    {!space.is_active ? <p className="text-sm text-muted">{t`This space is inactive and read-only.`}</p> : null}
    {access.manager ? <ItemEligibility makerspaceId={makerspaceId} area="booking" itemKey={`room:${space.id}`} /> : null}
    {access.manager || access.edit ? <BookingSpaceImage makerspaceId={makerspaceId} space={space} /> : null}
    {access.manager ? <PriceOverrideCard makerspaceId={makerspaceId} targetType="bookable_space" targetId={space.id} /> : null}
    {access.manager && space.clone_enabled ? <BookingCloneControl space={space} /> : null}
    {access.manager && space.staff_grants_enabled ? <BookingStaffAccess target={{ id: space.id }} makerspaceId={makerspaceId} /> : null}
    {drop.dialog}
  </div>;
}
