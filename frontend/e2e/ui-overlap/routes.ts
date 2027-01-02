import { memberRoutes, memberExclusions } from "./memberRoutes";
import { publicRoutes, publicExclusions } from "./publicRoutes";
import { platformRoutes, staffRoutes, staffExclusions, platformExclusions } from "./staffRoutes";

export type Target = string | RegExp;
export type Fixture = "organization" | "oauth" | "website" | "machineJob" | "card" | "campaign" | "payLink" | "technician"
  | "attendee" | "crew" | "eventOrder" | "seriesPass" | "shopOrder"
  | "programme" | "contributors" | "gallery" | "results" | "certificate"
  | "stageForms" | "travel" | "travelRequest" | "travelClaim" | "payout" | "sponsor"
  | "guestOrder" | "guestGift" | "guestPledge" | "ticketLinks" | "unsubscribe" | "hostingInvitation" | "hostingRequest";
export type Overlay = {
  open: Target;
  expect: Target;
  openRole?: "button" | "tab" | "link";
  role?: "dialog" | "menu" | "heading" | "button" | "tab";
  belowWidth?: number;
};
export type Screen = {
  name: string;
  path: string;
  patterns?: readonly string[];
  ready?: Target;
  readyFromSeed?: "eventTitle" | "bookableSpace" | "product" | "makerspaceName";
  readyRole?: "heading" | "button" | "link" | "textbox" | "tab" | "text";
  readyDisabled?: boolean;
  overlay?: Overlay;
  reveal?: string;
  memberTab?: string;
  staffTab?: string;
  stationWork?: boolean;
  eventStationWork?: boolean;
  auth?: "member" | "staff" | "platform" | "handover" | "assigned" | "enrollment";
  setup?: "areas" | "shop" | "stats";
  fixture?: Fixture;
  programmePath?: string;
  redirectedTo?: string;
  state?: "missing" | "utility";
  project?: "managed" | "utility";
  selectSponsor?: boolean;
  providerAttempt?: "supabase";
};
export type Exclusion = { reason: string; paths?: readonly string[]; staffTabs?: readonly string[] };

export const groups = [
  { name: "public", screens: publicRoutes },
  { name: "member", screens: memberRoutes },
  { name: "staff", screens: staffRoutes },
  { name: "superadmin", screens: platformRoutes },
] as const;

export const exclusions: readonly Exclusion[] = [
  ...publicExclusions, ...memberExclusions, ...staffExclusions, ...platformExclusions,
];

export const platformCredentialsReason =
  "Platform setup requires the platform account from seed_e2e --overlap or the E2E_SUPERADMIN credentials.";
