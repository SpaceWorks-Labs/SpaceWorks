import { ph, t } from "@lingui/core/macro";
import { assetStatusLabel } from "./panels/InventoryPanelShared";
import type { DirectLoanResolution } from "./DirectLoanReturnModal";
import type { ClaimableMember } from "./MemberClaimCodes";
import type { KitCount } from "../inventory/KitChecklist";

export type ProductOption = {
  id: number;
  name: string;
  storage_location: string;
  available_quantity: number;
  tracking_mode: string;
  is_public: boolean;
  public_self_checkout_enabled: boolean;
  is_archived: boolean;
};
export type ContainerOption = { id: number; label: string };
export type ContainerResponse = ContainerOption[] | { results: ContainerOption[] };
// Phase 7 D4 replaced the inline shape with ClaimableMember, which the claim-code
// surface also consumes: a member the desk can hand a tool to is the same member the
// desk can issue a claim code for, so one type keeps the two panels honest.
export type DirectLoanMember = ClaimableMember;
export type DirectLoanMemberResponse = DirectLoanMember[] | { count?: number; results: DirectLoanMember[] };
export type LineDraft = { key: number; productId: string; quantity: string };
/** `target` is the scanned thing as the due-time route reads it, such as "asset_id=5". */
export type ScannedPayload = { payload: string; label: string; target?: string };
export type ReturnLoanPayload = { loanId: number; evidenceId: number; notes: string; qrPayload: string; captureSource: "manual" | "camera";
  allowPartial: boolean; resolutions: DirectLoanResolution[]; kitChecklist?: KitCount[] };
export type QrResolveResponse = {
  target:
    | { type: "product"; id: number; name: string }
    | { type: "asset"; id: number; asset_tag: string; product: string; status: string }
    | { type: "box"; id: number; label: string; code: string };
};

/** A scanned tool as staff know it: its name, and its tag when it is one of several. */
export function scannedToolName(target: QrResolveResponse["target"], fallback: string) {
  if (target.type === "product") return target.name || fallback;
  if (target.type === "asset") return [target.product, target.asset_tag].filter(Boolean).join(" · ") || fallback;
  return target.label || target.code || fallback;
}

// P5-F3: one translated message per kind, with the asset status through the shared status labels.
export function labelForTarget(target: QrResolveResponse["target"], fallback: string) {
  if (target.type === "product") return t`Item: ${ph({ name: target.name || fallback })}`;
  if (target.type === "asset") return t`Unit: ${ph({ product: target.product })} | ${ph({ tag: target.asset_tag })} | ${ph({ status: assetStatusLabel(target.status) })}`;
  return t`Container: ${ph({ label: target.label || target.code || fallback })}`;
}
