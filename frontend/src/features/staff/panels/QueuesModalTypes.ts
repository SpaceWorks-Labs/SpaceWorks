import type { HardwareRequest } from "./Queues";
import type { KitCount } from "../../inventory/KitChecklist";

export type ReturnDueValues = {
  returnDueAt: string;
};

export type RejectRequestValues = {
  reason: string;
};

export type IssueReject =
  | { item_id: number; broken: number; disposition: "needs_fix" | "remove" }
  | { item_id: number; asset_qr_payload: string; disposition: "needs_fix" | "damaged" };

export type AssignIssueValues = {
  kitChecklist?: KitCount[];
  boxCode: string;
  evidenceId: number;
  remark: string;
  rejects: IssueReject[];
  assetQrPayloads: string[];
  issueQuantities: Record<number, number>;
  shortReason: string;
};

export type AssetReturnOutcome = "returned" | "damaged" | "missing";

export type ReturnRequestValues = {
  captureSource?: "list" | "manual" | "camera";
  kitChecklist?: KitCount[];
  evidenceId: number;
  boxCode: string;
  remark: string;
  resolutions: Array<{
    item_id: number;
    returned: number;
    damaged: number;
    missing: number;
    assets?: Array<{ asset_id: number; outcome: AssetReturnOutcome }>;
  }>;
};

export type FormModalProps<T> = {
  row: HardwareRequest | null;
  open: boolean;
  pending: boolean;
  error: string;
  onClose: () => void;
  onSubmit: (values: T) => void;
};
