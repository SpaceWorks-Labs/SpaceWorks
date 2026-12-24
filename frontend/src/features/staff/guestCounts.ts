import type { StaffEvent } from "./eventsApiTypes";

/** Going and checked-in guests; crew places never count against capacity. */
export function guestCounts(event: Pick<StaffEvent, "registration_counts" | "crew_counts">) {
  const counts = event.registration_counts;
  return {
    going: counts.registered + counts.attended - (event.crew_counts?.going ?? 0),
    checkedIn: counts.attended - (event.crew_counts?.attended ?? 0),
  };
}
