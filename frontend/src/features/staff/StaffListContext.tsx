import { createContext } from "react";

export const StaffListContext = createContext<{ ownerName: string; canShare: boolean; actorId?: number; actions?: readonly string[]; isSuperadmin?: boolean;
  /** UI-TENANCY: the person reaches this space only through an organization grant (`source: "organization"`). */
  orgDerived?: boolean; makerspace?: { id: number; slug?: string; enabled_modules?: string[]; enabled_features?: string[];
    /** The space's IANA zone: its bookings, slots, pickups and due times read on its clock (decision 2306). */ timezone?: string } }>({ ownerName: "", canShare: false });
