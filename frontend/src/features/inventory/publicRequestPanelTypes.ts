import type { RequestCartItem } from "../../types/inventory";
import type { PendingIntake, SelfBody, SelfResult } from "./contextualIntake";
import type { RequestDraft } from "./useRequestDraft";

export type ActiveTab = "borrow" | "scan";

export type PublicRequestPanelProps = {
  items: RequestCartItem[];
  makerspaceSlug: string;
  onClear: () => void;
  disabled?: boolean;
  // The makerspace's policy: "contact" only where it has no member accounts (#80).
  requestAccess?: "contact";
  /** Lets the page open the panel straight on "Scan a tool" (the phone bar does). Uncontrolled when omitted. */
  activeTab?: ActiveTab;
  onActiveTabChange?: (tab: ActiveTab) => void;
  /** The page owns the draft so it survives the phone sheet unmounting this panel. Own state when omitted. */
  draft?: RequestDraft;
  /** The space's effective switches (bootstrap `features`); `loans.reservations` adds the collection window. */
  features?: readonly string[];
  makerspaceId?: number;
  modules?: readonly string[];
  /** Single-item forms submit ordinary requests; contextual kits belong to the catalogue. */
  contextual?: boolean;
  pendingOwner?: PendingIntake<SelfBody>; contextualLocked?: boolean;
  onContextLock?: () => void;
  onContextDone?: () => void;
  onContextSuccess?: (result: SelfResult, scope: string) => void;
  planConfirmed?: boolean;
  onNewRequest?: () => void;
};
