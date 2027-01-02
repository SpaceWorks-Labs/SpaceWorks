/** `GET auth/devices` and `DELETE auth/devices/<id>` (S-B), typed from the generated client. */
import type { KnownDevice, KnownDeviceList } from "../../generated/api";
import { staffRequest } from "../../lib/api";

export type { KnownDevice };
/**
 * `remembered_days`: how long a device stays remembered without a sign-in (strictest across staff spaces).
 * The page envelope (F6, P6-F13) is extended locally until the OpenAPI snapshot is regenerated.
 */
export type KnownDevices = KnownDeviceList & {
  count: number; next: string | null; previous: string | null; results: KnownDevice[];
};

export const listKnownDevices = (page = 1) =>
  staffRequest<KnownDevices>(page > 1 ? `/auth/devices?page=${page}` : "/auth/devices");

export const forgetKnownDevice = (id: number) => staffRequest<void>(`/auth/devices/${id}`, { method: "DELETE" });
