import { t } from "@lingui/core/macro";
import { Badge } from "../../components/ui";
import type { WarrantyStatus } from "./warrantyApi";

const statusTone: Record<WarrantyStatus, "success" | "warn" | "danger" | "neutral"> = {
  unknown: "neutral",
  active: "success",
  expiring_soon: "warn",
  expired: "danger",
};

const statusLabels = (): Record<WarrantyStatus, string> => ({
  unknown: t`Uncovered / no warranty`,
  active: t`Active`,
  expiring_soon: t`Expiring soon`,
  expired: t`Expired`,
});

export function WarrantyStatusBadge({ status }: { status: WarrantyStatus }) {
  return <Badge tone={statusTone[status]}>{statusLabels()[status]}</Badge>;
}
