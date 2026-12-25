import { WarrantySection } from "../../WarrantySection";

export function WarrantyTab({ machineId }: { machineId: number }) {
  return <WarrantySection key={machineId} hostKind="machine" hostId={machineId} />;
}
