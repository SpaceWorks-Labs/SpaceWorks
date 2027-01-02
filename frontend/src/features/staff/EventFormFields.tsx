import { t } from "@lingui/core/macro";
import type { ReactNode } from "react";
import type { EventPayload, StaffEvent } from "./eventsApi";
import { formInstant, formTime } from "../events/clockChange";
import { EventEssentialFields, EventMoreFields } from "./EventFieldGroups";

/** The three times are wall-clock text on the clock of `timezone_name`, never the browser's (screens-01a-r2 F1).
 *  A time that text cannot say is held as its instant (`formTime`). */
export type EventFormValues = Omit<EventPayload, "starts_at" | "ends_at" | "registration_cutoff_at"> & {
  starts_at: string;
  ends_at: string;
  registration_cutoff_at: string | null;
};

export const emptyEventForm: EventFormValues = {
  accent_preset: "", title: "", description: "", starts_at: "", ends_at: "", location: "", venue_address: "", venue_map_url: "",
  timezone_name: "", // the caller fills in the space's zone (useStaffSpaceZone)
  capacity: 0, payment_amount: "0.00", registration_requires_approval: false,
  registration_cutoff_at: null, registration_cutoff_lead_minutes: null,
  cancellation_cutoff_hours: null,
  show_registration_count: true,
  is_public: false, registration_audience: "members", category_id: null, tags: [],
  custom_form: null, listing: "listed", delivery_mode: "in_person",
};

export function valuesFor(event: StaffEvent): EventFormValues {
  const zone = event.timezone_name;
  return {
    accent_preset: event.accent_preset ?? "", title: event.title, description: event.description,
    starts_at: formTime(event.starts_at, zone), ends_at: formTime(event.ends_at, zone),
    timezone_name: zone,
    location: event.location, venue_address: event.venue_address ?? "", venue_map_url: event.venue_map_url ?? "", capacity: event.capacity,
    payment_amount: event.payment_amount,
    registration_requires_approval: event.registration_requires_approval,
    registration_cutoff_at: event.registration_cutoff_at ? formTime(event.registration_cutoff_at, zone) : null,
    registration_cutoff_lead_minutes: event.registration_cutoff_lead_minutes,
    cancellation_cutoff_hours: event.cancellation_cutoff_hours ?? null,
    show_registration_count: event.show_registration_count ?? true,
    is_public: event.is_public, registration_audience: event.registration_audience ?? "members", category_id: event.category_id ?? null, tags: event.tags ?? [],
    custom_form: event.custom_form,
    listing: event.listing ?? "listed", delivery_mode: event.delivery_mode ?? "in_person",
    // Only an editor of a space with online events reads the link; otherwise it is never resent.
    ...(event.join_url ? { join_url: event.join_url } : {}),
  };
}

export function payloadFor(values: EventFormValues): EventPayload {
  const instant = (text: string) => formInstant(text, values.timezone_name) ?? text;
  return {
    ...values, tags: (values.tags ?? []).map((tag) => tag.trim()).filter(Boolean), title: values.title.trim(), description: values.description.trim(),
    location: values.location.trim(), venue_address: (values.venue_address ?? "").trim(), venue_map_url: (values.venue_map_url ?? "").trim(), starts_at: instant(values.starts_at),
    ends_at: instant(values.ends_at),
    registration_cutoff_at: values.registration_cutoff_at ? instant(values.registration_cutoff_at) : null,
  };
}

export function EventFields({ values, setValues, disabled = false, approvalLocked = false, settings = false, canEditDetails = true, canEditSchedule = true, canEditPrice = true, organizationAudienceEnabled = false, onlineEnabled = false, layout = "all", moreExtras, formError, formNotice }: {
  values: EventFormValues; setValues: (values: EventFormValues) => void;
  disabled?: boolean; approvalLocked?: boolean; settings?: boolean;
  canEditDetails?: boolean; canEditSchedule?: boolean; canEditPrice?: boolean; organizationAudienceEnabled?: boolean;
  /** The events.online_delivery switch is on: show how people attend and the join link. */
  onlineEnabled?: boolean;
  /** "split" tucks everything past the essentials into a collapsed "More options"; "essentials" omits it. */
  layout?: "all" | "split" | "essentials";
  /** Extra create-time steps (partners, organizers) that belong behind "More options". */
  moreExtras?: ReactNode;
  /** The server's refusal of the registration form, shown under its builder. */
  formError?: string;
  /** What the server says about the stored registration form. */
  formNotice?: string | null;
}) {
  // Event staff grants split editing three ways: details, schedule (publish) and price (manager).
  const group = { values, setValues, settings, formError, formNotice, organizationAudienceEnabled, onlineEnabled, approvalLocked,
    details: disabled || !canEditDetails, schedule: disabled || !canEditSchedule, price: disabled || !canEditPrice };
  const grid = settings ? "divide-y divide-line" : "grid gap-4 sm:grid-cols-2";
  if (layout === "essentials") return <div className={grid}><EventEssentialFields {...group} /></div>;
  if (layout === "all") return <div className={grid}><EventEssentialFields {...group} /><EventMoreFields {...group} /></div>;
  return <div className="grid gap-4">
    <div className={grid}><EventEssentialFields {...group} /></div>
    {moreExtras && values.registration_audience === "participating_organizations" ? <p role="note" className="text-sm text-muted">{t`Choose the participating organizations under More options.`}</p> : null}
    {/* A required control inside a closed disclosure cannot take focus, so a failed submit opens it. */}
    <details className="rounded-xl border border-line bg-panel" open={formError ? true : undefined} onInvalidCapture={(event) => { event.currentTarget.open = true; }}>
      <summary className="flex min-h-11 cursor-pointer items-center px-4 py-3 text-sm font-semibold text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">{t`More options`}</summary>
      <div className="grid gap-4 border-t border-line p-4">
        <p className="text-sm text-muted">{t`Description, price, cutoffs, approval, the registration form and partners. Every option can be changed later in the event's settings.`}</p>
        <div className={grid}><EventMoreFields {...group} /></div>
        {moreExtras}
      </div>
    </details>
  </div>;
}
