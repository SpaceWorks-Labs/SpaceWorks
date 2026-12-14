import { useMutation } from "@tanstack/react-query";
import type { ApiPath } from "../../generated/api";
import { staffRequest } from "../../lib/api";
import { StructuredApiError } from "../../lib/api/errors";
import type { CustomAnswers } from "../forms/customFormTypes";
import { useSpaceInvalidation, type BookableSpace, type Booking } from "./bookingsApi";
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
      return staffRequest<Booking>(pathFor(kind === "details" ? DETAILS : TIME, bookingId), {
        method: kind === "details" ? "PATCH" : "POST", body: JSON.stringify(body),
      });
    }, onSuccess: invalidate,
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
