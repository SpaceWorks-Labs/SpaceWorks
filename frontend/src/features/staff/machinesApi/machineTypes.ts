import { staffRequest } from "../../../lib/api";
import type {
  MachineTypePricing as PricingRow,
  MachineTypePricingList,
  MachineTypePricingSet as PricingSet,
} from "../../../generated/api";
import type { MachineCollection, MachineType, MachineTypeCapabilityConfig } from "./types";

/** `updated_at` goes back as `expected_updated_at`: the server answers 409 `stale_version` when a colleague saved in between (screens-02b-r3 F1). */
export type MachineTypePricing = PricingRow & { updated_at?: string | null };
export type MachineTypePricingSet = PricingSet & { expected_updated_at?: string | null };

// Mirrors backend `printer_capabilities.is_printer_type`: the built-in printer is the GLOBAL
// type, not merely one slugged `3d_printer`. A makerspace may legally create a local type with
// that slug, and matching on the slug alone would mount the printer console for it -- applying
// printer-only fields to a generic service and querying the same slug from two sections, which
// duplicates and mixes their jobs.
export function isBuiltinPrinterType(machineType: Pick<MachineType, "slug" | "makerspace"> | undefined) {
  return !!machineType && machineType.makerspace === null && machineType.slug === "3d_printer";
}

export function getMachineTypes(makerspaceId: number) {
  return staffRequest<MachineCollection<MachineType>>(`/admin/makerspace/${makerspaceId}/machine-types`);
}

export function createMachineType(
  makerspaceId: number,
  payload: Pick<MachineType, "slug" | "name" | "icon"> & { capability_config: MachineTypeCapabilityConfig },
) {
  return staffRequest<MachineType>(`/admin/makerspace/${makerspaceId}/machine-types`, {
    method: "POST", body: JSON.stringify(payload),
  });
}

export function updateMachineType(
  makerspaceId: number,
  typeId: number,
  payload: Pick<MachineType, 'name' | 'icon'> & { capability_config: MachineTypeCapabilityConfig },
) {
  return staffRequest<MachineType>(`/admin/makerspace/${makerspaceId}/machine-types/${typeId}`, {
    method: 'PATCH', body: JSON.stringify(payload),
  });
}

export function getMachineTypePricing(makerspaceId: number) {
  return staffRequest<Omit<MachineTypePricingList, "results"> & { results: MachineTypePricing[] }>(`/admin/makerspace/${makerspaceId}/machine-type-pricing`);
}

export function setMachineTypePricing(
  makerspaceId: number,
  machineTypeId: number,
  payload: MachineTypePricingSet,
) {
  return staffRequest<MachineTypePricing>(
    `/admin/makerspace/${makerspaceId}/machine-type-pricing/${machineTypeId}`,
    { method: "PUT", body: JSON.stringify(payload) },
  );
}
