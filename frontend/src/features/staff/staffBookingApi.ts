import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { IncludedHoursSummary } from "../payments/IncludedHoursLine";

import { invalidatePaymentViews } from "./paymentsApi";
import { staffRequest } from "../../lib/api";
import type { CustomAnswers } from "../forms/customFormTypes";
import { bookingKeys, type Booking, type Paginated } from "./bookingsApi";
import { useOperationId } from "./eventProgramme/useOperationId";

export type RecurringBookingResult = { occurrences: { occurrence: number; booking_id: number | null; status: string; detail: string; starts_at: string; ends_at: string }[] };

export type StaffBookingPayload = {
  count?: number;
  interval_weeks?: number;
  /** Omitted only for a house booking. */
  member_id?: number;
  /** Decision 223 (h): a staff-only house booking -- no member booker, no charge, no plan hours. */
  house?: boolean;
  starts_at: string;
  ends_at: string;
  note: string;
  custom_answers?: CustomAnswers;
  /** Digest from the staff price preview; 409 `price_changed` creates nothing (decision 216). */
  price_confirmation?: string;
};

/** The room price a staff booking will charge, bound to room, member, window and charge mode. */
export type StaffBookingQuote = {
  charges: "tracked" | "off";
  quote: { currency: string; total: string; discount_total: string; included_hours?: IncludedHoursSummary | null } | null;
  price_confirmation: string;
  /** Decision 221(d): plan hours this booking uses; null when none (also sent when charges are off). */
  included_hours?: IncludedHoursSummary | null;
};

export function previewStaffBookingPrice(spaceId: number, body: { member_id: number; starts_at: string; ends_at: string }) {
  return staffRequest<StaffBookingQuote>(`/admin/spaces/${spaceId}/bookings/quote/`, {
    method: "POST", body: JSON.stringify(body),
  });
}

export function getBookingMachineTypes(makerspaceId: number, page: number) {
  return staffRequest<Paginated<{ id: number; name: string }>>(
    `/admin/makerspaces/${makerspaceId}/booking-machine-types/?page=${page}`,
  );
}

export type BookingEligibleMember = { member_id: number; display_name: string };

/** Members staff may book for, searched on the server; the API refuses a one-letter term. */
export function useBookingEligibleMembers(spaceId: number, term: string) {
  const q = term.trim().length >= 2 ? term.trim() : "";
  return useQuery({
    queryKey: ["booking-eligible-members", spaceId, q],
    queryFn: () => staffRequest<Paginated<BookingEligibleMember>>(
      `/admin/spaces/${spaceId}/eligible-members/${q ? `?q=${encodeURIComponent(q)}` : ""}`,
    ),
  });
}

export function useStaffCreateBooking(makerspaceId: number, spaceId: number) {
  const queryClient = useQueryClient();
  const operationId = useOperationId();
  return useMutation({
    mutationFn: (payload: StaffBookingPayload) => staffRequest<Booking | RecurringBookingResult>(
      `/admin/spaces/${spaceId}/${payload.count ? "recurring-bookings" : "bookings"}/`, {
        method: "POST", headers: { "Idempotency-Key": operationId({ makerspaceId, spaceId, payload }) }, body: JSON.stringify(payload),
      },
    ),
    onSuccess: async () => {
      operationId(null);
      invalidatePaymentViews(queryClient, makerspaceId);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: bookingKeys.spaces(makerspaceId) }),
        queryClient.invalidateQueries({ queryKey: bookingKeys.bookings(spaceId) }),
        queryClient.invalidateQueries({ queryKey: ["public-space-availability"] }),
        queryClient.invalidateQueries({ queryKey: ["operations-report"] }),
        queryClient.invalidateQueries({ queryKey: ["booking-queue", makerspaceId] }),
        queryClient.invalidateQueries({ queryKey: ["included-hours", makerspaceId] }),
      ]);
    },
  });
}
