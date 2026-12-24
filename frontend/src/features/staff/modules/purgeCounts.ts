import { ph, t } from "@lingui/core/macro";

import { appLabel } from "./appLabel";

/** The records people recognise, by backend model. Every other model is counted under its area. */
const recordNames = (): Record<string, string> => ({
  "bookings.BookableSpace": t`Bookable rooms`, "bookings.Booking": t`Bookings`, "bookings.BookingBroadcast": t`Booking messages`,
  "card_designs.CardDesign": t`Card designs`, "devices.Device": t`Devices`,
  "event_reimbursements.ReimbursementClaim": t`Reimbursement claims`, "event_reimbursements.GrantRequest": t`Grant requests`,
  "events.Event": t`Events`, "events.EventSeries": t`Event series`, "events.EventRegistration": t`Event registrations`,
  "events.EventAttendanceCertificate": t`Attendance certificates`, "events.EventBroadcast": t`Event messages`,
  "events.EventFeedbackResponse": t`Feedback answers`,
  "integrations.NotificationDestination": t`Notification destinations`, "integrations.EmailLog": t`Sent email records`,
  "operations.StockTransfer": t`Stock transfers`,
  "machines.MachineServiceRequest": t`Machine service requests`, "machines.MachineUsageEntry": t`Machine usage entries`,
  "maintenance.MaintenanceLog": t`Maintenance logs`, "maintenance.MaintenanceSchedule": t`Maintenance schedules`,
  "makerspaces.MemberCard": t`Member cards`, "makerspaces.MemberProfile": t`Member profiles`, "makerspaces.MemberProject": t`Member projects`,
  "makerspaces.MembershipPlan": t`Membership plans`, "makerspaces.MembershipRequest": t`Membership applications`,
  "makerspaces.MembershipTerm": t`Membership terms`, "makerspaces.InvitationRequest": t`Invitation requests`,
  "operations.StocktakeSession": t`Stock counts`, "operations.SavedView": t`Saved views`, "operations.ReportSchedule": t`Report schedules`,
  "shop.ShopOrder": t`Shop orders`,
});

/** What a module purge deletes, in the reader's language: named records first, the rest summed per area (screens-04 L5). */
export function purgeCounts(counts: Record<string, number>): { name: string; count: number }[] {
  const names = recordNames();
  const named: { name: string; count: number }[] = [];
  const rest = new Map<string, number>();
  for (const [model, count] of Object.entries(counts)) {
    if (names[model]) named.push({ name: names[model], count });
    else { const app = model.split(".")[0]; rest.set(app, (rest.get(app) ?? 0) + count); }
  }
  return [...named, ...[...rest].map(([app, count]) => ({ name: t`${ph({ area: appLabel(app) })}: other records`, count }))];
}
