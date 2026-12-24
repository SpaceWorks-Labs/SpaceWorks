import { ph, t } from "@lingui/core/macro";
import { useMutation } from "@tanstack/react-query";
import { toast } from "../../components/ui/toastStore";
import type { ApiPath } from "../../generated/api";
import { staffRequest } from "../../lib/api";
import { StructuredApiError } from "../../lib/api/errors";
import type { CustomAnswers } from "../forms/customFormTypes";
import { useSpaceInvalidation, type BookableSpace, type Booking } from "./bookingsApi";
type MovedBooking = Booking & { price_left_standing?: { old_price: string; new_price: string; currency: string } };
import { useOperationId } from "./eventProgramme/useOperationId";

const DETAILS: ApiPath = "/api/v1/admin/bookings/{id}/details/";
const TIME: ApiPath = "/api/v1/admin/bookings/{id}/time/";
const CLONE: ApiPath = "/api/v1/admin/spaces/{id}/clone/";
const pathFor = (path: ApiPath, id: number) => path.replace("/api/v1", "").replace("{id}", String(id));

export function useEditBooking(makerspaceId: number, spaceId: number, bookingId: number) {
  const invalidate = useSpaceInvalidation(makerspaceId, spaceId);
  return useMutation({
    mutationFn: (payload: { kind: "details"; note?: string; custom_answers?: CustomAnswers } | { kind: "time"; starts_at: string; ends_at: string; price_confirmation?: string }) => {
      const { kind, ...body } = payload;
      return staffRequest<MovedBooking>(pathFor(kind === "details" ? DETAILS : TIME, bookingId), {
        method: kind === "details" ? "PATCH" : "POST", body: JSON.stringify(body),
      });
    }, onSuccess: (moved) => {
      // Decision 2222. A toast, because the refreshed list remounts the editor that asked for the move.
      const kept = moved?.price_left_standing;
      if (kept) toast(t({ id: "staff.bookings.priceStands", message: `Booking moved, but the old price of ${ph({ oldPrice: `${kept.currency} ${kept.old_price}` })} still stands: it is paid or may be being paid. Check Money. Refund any extra there; to collect more, cancel this booking and book the new time.` }), { tone: "error" });
      return invalidate();
    },
    // UI-EDIT-A: a refused move or edit (the booking changed state, or the slot was taken) refreshes the list so the
    // drawer shows the booking as it is now; a price change keeps the list as is and asks for confirmation instead.
    onError: (error) => { if (error instanceof StructuredApiError && error.status === 409 && error.code !== "price_changed") void invalidate(); },
  });
}

export function useCloneBookingSpace(makerspaceId: number, spaceId: number) {
  const invalidate = useSpaceInvalidation(makerspaceId, spaceId);
  const operationId = useOperationId();
  return useMutation({
    mutationFn: (copyRules: boolean) => staffRequest<BookableSpace>(pathFor(CLONE, spaceId), {
      method: "POST", headers: { "Idempotency-Key": operationId({ makerspaceId, spaceId, copyRules }) },
      body: JSON.stringify({ copy_booking_rules: copyRules }),
    }), onSuccess: () => {
      operationId(null);
      return invalidate();
    },
  });
}
