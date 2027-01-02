import { ph, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ErrorText } from "../../../components/ui";
import { FlowLayout } from "../../../components/layouts";
import { staffRequest } from "../../../lib/api";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { readTypedNumber } from "../../../lib/typedNumber";
import { invalidateInventoryViews, invalidatePrintingViews } from "../queryInvalidation";
import type { Machine } from "../machinesApi";
import {
  HardwareMoveForm,
  PrintingMoveForm,
  type HardwareForm,
  type PrintingForm,
} from "./ProcurementMoveForms";
import type { ToBuyItem } from "./ProcurementPanelRows";
import { categoryResults, type CategoryListResponse, type Makerspace, useStaffGet } from "./shared";

type ListResponse<T> = { results: T[] };
type PrinterOption = Pick<Machine, "id" | "name">;

export function ProcurementMoveModal({ item, makerspace, onClose, onMoved }: {
  item: ToBuyItem | null;
  makerspace: Makerspace;
  onClose: () => void;
  onMoved: () => void;
}) {
  const queryClient = useQueryClient();
  const open = Boolean(item);
  const isHardware = item?.kind === "hardware";
  const [hardware, setHardware] = useState<HardwareForm>(() => hardwareDefaults(null));
  const [printing, setPrinting] = useState<PrintingForm>(printingDefaults);

  const categories = useStaffGet<CategoryListResponse>(["categories", makerspace.id], `/admin/makerspace/${makerspace.id}/categories`, open && isHardware);
  const printers = useStaffGet<ListResponse<PrinterOption>>(["printer-machines", makerspace.id], `/admin/makerspace/${makerspace.id}/machines?machine_type=3d_printer`, open && !isHardware);

  const moveHardware = useMutation({
    mutationFn: () => {
      if (!item) return Promise.reject(new Error(t`Select an item first.`));
      return staffRequest(`/procurement/to-buy/${item.id}/move-to-inventory`, { method: "POST", body: JSON.stringify(hardwarePayload(hardware)) });
    },
    onSuccess: () => {
      invalidateInventoryViews(queryClient, makerspace.id, makerspace.slug);
      queryClient.invalidateQueries({ queryKey: ["procurement", makerspace.id] });
      onMoved();
      onClose();
    },
  });
  const movePrinting = useMutation({
    mutationFn: () => {
      if (!item) return Promise.reject(new Error(t`Select an item first.`));
      return staffRequest(`/procurement/to-buy/${item.id}/move-to-printing`, { method: "POST", body: JSON.stringify(printingPayload(printing)) });
    },
    onSuccess: () => {
      invalidateInventoryViews(queryClient, makerspace.id, makerspace.slug);
      invalidatePrintingViews(queryClient);
      queryClient.invalidateQueries({ queryKey: ["procurement", makerspace.id] });
      onMoved();
      onClose();
    },
  });

  useEffect(() => {
    setHardware(hardwareDefaults(item));
    setPrinting(printingDefaults());
    // The last item's refusal does not belong to this one.
    moveHardware.reset();
    movePrinting.reset();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per item; the mutations are new objects every render
  }, [item]);

  const pending = moveHardware.isPending || movePrinting.isPending;
  const error = moveHardware.error ?? movePrinting.error;
  const canSubmit = isHardware ? canSubmitHardware(hardware) : canSubmitPrinting(printing);

  return <FlowLayout presentation="dialog" open={open} title={isHardware ? t`Move to inventory` : t`Move to printing`} subject={item ? t`${ph({ name: item.name })} · ${ph({ quantity: item.quantity })} received` : ""}
    state={{ status: "ready" }} steps={[{ key: "destination", label: t`Choose a destination`, state: "current" }]} current="destination" onCancel={onClose}
    footer={{ next: { label: t`Move`, pending, pendingLabel: t`Moving…`, disabled: !canSubmit, disabledReason: t`Choose a destination and complete the required fields.`, onClick: () => isHardware ? moveHardware.mutate() : movePrinting.mutate() } }}
    work={<div className="grid gap-4">{isHardware ? <HardwareMoveForm form={hardware} setForm={setHardware} makerspaceId={makerspace.id} categories={categoryResults(categories.data)} />
      : <PrintingMoveForm form={printing} setForm={setPrinting} printers={printers.data?.results ?? []} />}
      <ErrorText message={error instanceof Error ? error.message : undefined} />
      <ErrorText message={categories.error?.message || printers.error?.message} />
    </div>} />;
}

function hardwareDefaults(item: ToBuyItem | null): HardwareForm {
  return {
    mode: "create",
    quantity: String(item?.quantity ?? 1),
    productId: "",
    name: item?.name ?? "",
    description: "",
    category: "",
    box: "",
    trackingMode: "quantity",
    isPublic: true,
    publicAvailabilityMode: "status_only",
    showPublicCount: false,
    publicSelfCheckoutEnabled: false,
  };
}

function printingDefaults(): PrintingForm {
  return {
    target: "spool",
    printerId: "",
    material: "PLA",
    color: "",
    brand: "",
    initialWeight: "1000",
    remainingWeight: "1000",
    printerName: "",
    printerModel: "",
    printerStatus: "active",
  };
}

/** line-web-04b r6: an emptied or unreadable count or weight stops the move; it never becomes 1 or 0. */
const receivedCount = (form: HardwareForm) => parseIntegerDraft(form.quantity, 1).value;
const weightEntered = (text: string) => { const read = readTypedNumber(text, 2, "en-US"); return read.state === "number" && read.value >= 0; };

function hardwarePayload(form: HardwareForm) {
  if (form.mode === "topup") return { mode: "topup", product_id: Number(form.productId), quantity: receivedCount(form) };
  return {
    mode: "create",
    quantity: receivedCount(form),
    name: form.name.trim(),
    description: form.description,
    category: form.category ? Number(form.category) : null,
    box: form.box ? Number(form.box) : null,
    tracking_mode: form.trackingMode,
    is_public: form.isPublic,
    public_availability_mode: form.publicAvailabilityMode,
    show_public_count: form.showPublicCount,
    public_self_checkout_enabled: form.publicSelfCheckoutEnabled,
  };
}

function printingPayload(form: PrintingForm) {
  if (form.target === "printer") {
    return { target: "printer", name: form.printerName.trim(), model: form.printerModel.trim(), status: form.printerStatus, is_active: true };
  }
  return {
    target: "spool",
    printer: form.printerId ? Number(form.printerId) : null,
    material: form.material.trim(),
    color: form.color.trim(),
    brand: form.brand.trim(),
    initial_weight_grams: form.initialWeight,
    remaining_weight_grams: form.remainingWeight,
    is_active: true,
  };
}

function canSubmitHardware(form: HardwareForm) {
  if (receivedCount(form) === null) return false;
  if (form.mode === "topup") return Boolean(form.productId);
  return Boolean(form.name.trim());
}

function canSubmitPrinting(form: PrintingForm) {
  if (form.target === "printer") return Boolean(form.printerName.trim());
  return Boolean(form.material.trim()) && weightEntered(form.initialWeight) && weightEntered(form.remainingWeight);
}
