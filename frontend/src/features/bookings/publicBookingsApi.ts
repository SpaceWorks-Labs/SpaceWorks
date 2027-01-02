import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { ApiPath } from "../../generated/api";
import { StructuredApiError, tenantMemberRequest, tenantPublicRequest } from "../../lib/api";
import { collectPublicPages } from "../../lib/collectPublicPages";
import type { PaginatedResponse } from "../../types/inventory";
import type { CustomAnswers, VersionedCustomFormSchema } from "../forms/customFormTypes";
import type { GalleryPhoto } from "../../components/ui/Gallery";
import { useOperationId } from "../staff/eventProgramme/useOperationId";

export type PublicBookableSpace = {
  public_token: string;
  name: string;
  kind: "dev_room" | "bench" | "meeting" | "other" | "machine";
  description: string;
  capacity: number;
  location: string;
  image_url: string;
  /** Ordered place photos (Phase 2 gallery); absent on older servers. */
  photos?: GalleryPhoto[];
  approval_mode: "instant" | "approve";
  custom_form: VersionedCustomFormSchema;
  show_public_availability: boolean;
  show_public_booker_names: boolean;
  /** DEFECTS-UXA B4: the space's IANA zone, from its makerspace; absent on older servers. */
  timezone?: string;
};

export type PublicAvailability = {
  public_token: string;
  starts_at: string;
  ends_at: string;
  timezone: string;
  opening_intervals: { starts_at: string; ends_at: string }[];
  /** `tentative`: a pending event hold (decision 223 m); its `booker_name` is always null.
   *  `booking_id`: opaque, stable per booking (decision 2093); absent on servers that predate it. */
  availability: { booking_id?: string; starts_at: string; ends_at: string; booker_name: string | null; tentative?: boolean }[] | null;
  /** Time the room cannot be booked; never detailed. Absent on servers that predate it. */
  unavailable?: PublicBusyBlock[];
};

export type PublicBusyBlock = { starts_at: string; ends_at: string; kind: "unavailable" | "closed" };

export type PublicBookingInput = {
  starts_at: string;
  ends_at: string;
  custom_answers?: CustomAnswers | null;
  website?: string;
  /** Optional, machine-time bookings only: an event the member may act for (decision 342). */
  event_id?: number;
  /** The digest of the price preview the member saw (lane L15); 409 `price_changed` if it moved. */
  quote_digest?: string;
};

export type PublicBookingResult = { status: "pending" | "confirmed"; public_token?: string; confirmation_available?: boolean; amount_due?: string | null; currency?: string | null; pay_online?: boolean };

const SPACES_PATH: ApiPath = "/api/v1/public/{makerspace_slug}/spaces/";
const AVAILABILITY_PATH: ApiPath = "/api/v1/public/{makerspace_slug}/spaces/{public_token}/availability/";
const BOOK_PATH: ApiPath = "/api/v1/public/{makerspace_slug}/spaces/{public_token}/book/";

function pathFor(path: ApiPath, slug: string, token?: string) {
  return path.replace("/api/v1", "")
    .replace("{makerspace_slug}", encodeURIComponent(slug))
    .replace("{public_token}", encodeURIComponent(token ?? ""));
}

export const publicBookingKeys = {
  all: (slug: string) => ["public-spaces", slug] as const,
  availabilityPrefix: (slug: string, token: string) => ["public-space-availability", slug, token] as const,
  availability: (slug: string, token: string, startsAt: string, endsAt: string) =>
    [...publicBookingKeys.availabilityPrefix(slug, token), startsAt, endsAt] as const,
};

export function usePublicSpaces(slug: string) {
  return useQuery({
    queryKey: publicBookingKeys.all(slug),
    queryFn: ({ signal }) => collectPublicPages(page => tenantPublicRequest<PaginatedResponse<PublicBookableSpace>>(
      slug, pathFor(SPACES_PATH, slug) + (page > 1 ? `?page=${page}` : ""), { signal },
    )),
    enabled: Boolean(slug),
    retry: (count, error) => !(error instanceof StructuredApiError && error.status < 500) && count < 2,
  });
}

export function usePublicAvailability(slug: string, token: string, startsAt: string, endsAt: string, enabled = true) {
  return useQuery({
    queryKey: publicBookingKeys.availability(slug, token, startsAt, endsAt),
    queryFn: () => {
      const query = new URLSearchParams({ starts_at: startsAt, ends_at: endsAt });
      return tenantPublicRequest<PublicAvailability>(slug, pathFor(AVAILABILITY_PATH, slug, token) + "?" + query);
    },
    enabled: enabled && Boolean(slug && token && startsAt && endsAt),
    retry: (count, error) => !(error instanceof StructuredApiError && error.status < 500) && count < 2,
  });
}

export function useSubmitPublicBooking(slug: string, token: string) {
  const queryClient = useQueryClient();
  const operationId = useOperationId();
  return useMutation({
    mutationFn: (payload: PublicBookingInput) => tenantMemberRequest<PublicBookingResult>(
      slug,
      pathFor(BOOK_PATH, slug, token),
      { method: "POST", headers: { "Idempotency-Key": operationId({ slug, token, payload }) }, body: JSON.stringify(payload) },
    ),
    onError: (error) => {
      if (error instanceof StructuredApiError && error.status === 409 && error.code === "booking_conflict") {
        return queryClient.invalidateQueries({ queryKey: publicBookingKeys.availabilityPrefix(slug, token) });
      }
    },
    onSuccess: async (result) => {
      operationId(null);
      await queryClient.invalidateQueries({ queryKey: ["member", slug] });
      if (result.status === "confirmed") {
        await queryClient.invalidateQueries({ queryKey: publicBookingKeys.availabilityPrefix(slug, token) });
      }
    },
  });
}
