import { ph, t } from "@lingui/core/macro";
import { useEffect, useId, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../../../lib/api";
import { placeFieldErrors } from "../../../../lib/api/errors";
import { wireFieldErrors } from "../../fieldErrorWiring";
import { ImageUploader } from "../../ImageUploader";
import {
  createMachine,
  isBuiltinPrinterType,
  machineImageEndpoint,
  machineKeys,
  type Machine,
  type MachineType,
} from "../../machinesApi";
import { useReportUnsaved } from "./typeWizard/unsavedStep";
import { BoxArt } from "../../../../components/BoxSpinner";

type Props = {
  makerspaceId: number;
  machineType: MachineType;
  onCreated: (machineId: number) => void;
  /** Called from the post-create step's Done, after photo/warranty details (dialog hosts close here). */
  onDone?: () => void;
  /** Hosts that render their own primary (a dialog footer) hide the form's submit button. */
  hideSubmit?: boolean;
  onPendingChange?: (pending: boolean) => void;
};

type WarrantyForm = {
  purchased_on: string;
  warranty_expires_on: string;
  vendor_name: string;
  vendor_contact: string;
};

const emptyWarranty: WarrantyForm = {
  purchased_on: "",
  warranty_expires_on: "",
  vendor_name: "",
  vendor_contact: "",
};
const focusRing = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";

export function MachineCreateForm({ makerspaceId, machineType, onCreated, onDone, hideSubmit = false, onPendingChange }: Props) {
  const queryClient = useQueryClient();
  const submitting = useRef(false);
  const confirmationRef = useRef<HTMLParagraphElement>(null);
  const [name, setName] = useState("");
  const [model, setModel] = useState("");
  const [location, setLocation] = useState("");
  const [createdMachine, setCreatedMachine] = useState<Machine | null>(null);
  const [warrantyForm, setWarrantyForm] = useState<WarrantyForm>(emptyWarranty);
  const wantsModel = isBuiltinPrinterType(machineType);
  const errorIds = useId();

  const create = useMutation({
    mutationFn: () => createMachine(makerspaceId, {
      name: name.trim(),
      machine_type_id: machineType.id,
      location: location.trim(),
      notes: "",
      firmware_version: "",
      camera_feed_url: "",
      ...(wantsModel && model.trim() ? { type_payload: { model: model.trim() } } : {}),
    }),
    onSuccess: async (machine) => {
      setCreatedMachine(machine);
      onCreated(machine.id);
      await queryClient.invalidateQueries({ queryKey: machineKeys.list(makerspaceId) });
    },
    onSettled: () => {
      submitting.current = false;
      onPendingChange?.(false);
    },
  });

  const warranty = useMutation({
    mutationFn: (machineId: number) => {
      const payload = Object.fromEntries(
        Object.entries(warrantyForm).filter(([, value]) => value.trim()),
      );
      return staffRequest(`/admin/machines/${machineId}/warranty`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
    },
    onSuccess: (_saved, machineId) => Promise.all([
      queryClient.invalidateQueries({ queryKey: ["warranty", "machine", machineId] }),
      queryClient.invalidateQueries({ queryKey: ["warranties"] }),
      queryClient.invalidateQueries({ queryKey: machineKeys.list(makerspaceId) }),
    ]),
  });

  useEffect(() => {
    if (createdMachine) confirmationRef.current?.focus();
  }, [createdMachine]);

  const updateWarranty = (field: keyof WarrantyForm, value: string) => {
    warranty.reset();
    setWarrantyForm((current) => ({ ...current, [field]: value }));
  };
  const hasWarrantyDetails = Object.values(warrantyForm).some((value) => value.trim());
  useReportUnsaved(createdMachine ? hasWarrantyDetails && !warranty.isSuccess : Boolean(name.trim() || model.trim() || location.trim()));
  // UX-B: a 400 sits on the field it names; anything else stays in the form's alert.
  const placed = placeFieldErrors(create.error, wantsModel ? ["name", "type_payload", "location"] : ["name", "location"]);
  const wire = wireFieldErrors(placed.on, errorIds);
  const nameError = wire("name");
  const modelError = wire("type_payload");
  const locationError = wire("location");

  const finish = () => {
    setName("");
    setModel("");
    setLocation("");
    setWarrantyForm(emptyWarranty);
    setCreatedMachine(null);
    create.reset();
    onDone?.();
    warranty.reset();
  };

  const refreshMachine = async () => {
    if (!createdMachine) return;
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: machineKeys.detail(createdMachine.id) }),
      queryClient.invalidateQueries({ queryKey: machineKeys.list(makerspaceId) }),
    ]);
  };

  return (
    <section className="grid gap-4 border-b border-line p-3" aria-labelledby={`add-machine-${machineType.id}`}>
      <form id="machine-create-form"
        className="grid gap-3 sm:grid-cols-2 sm:items-end"
        onSubmit={(event) => {
          event.preventDefault();
          if (submitting.current || create.isPending || createdMachine || !name.trim()) return;
          submitting.current = true;
          onPendingChange?.(true);
          create.mutate();
        }}
      >
        <h3 className="title-section sm:col-span-2" id={`add-machine-${machineType.id}`}>
          {t`Add ${ph({ machineTypeName: machineType.name })}`}
        </h3>
        <label className="sr-only" htmlFor={`machine-name-${machineType.id}`}>{t`Machine name`}</label>
        <label className="eyebrow grid gap-1" htmlFor={`machine-name-${machineType.id}`}>
          {t`Name`}<input
            id={`machine-name-${machineType.id}`}
            className={`desk-input min-h-11 ${focusRing}`}
            value={name}
            onChange={(event) => setName(event.target.value)}
            required
            disabled={!!createdMachine}
            {...nameError.control}
          />{nameError.message}
        </label>
        {wantsModel ? (
          <>
            <label className="sr-only" htmlFor={`machine-model-${machineType.id}`}>{t`Printer model`}</label>
            <label className="eyebrow grid gap-1" htmlFor={`machine-model-${machineType.id}`}>
              {t`Make and model`}<input
                id={`machine-model-${machineType.id}`}
                className={`desk-input min-h-11 ${focusRing}`}
                value={model}
                onChange={(event) => setModel(event.target.value)}
                placeholder={t`e.g. Prusa MK4`}
                disabled={!!createdMachine}
                {...modelError.control}
              />{modelError.message}
            </label>
          </>
        ) : null}
        <label className="eyebrow grid gap-1">
          {t`Location`}<input
            className={`desk-input min-h-11 ${focusRing}`}
            value={location}
            onChange={(event) => setLocation(event.target.value)}
            disabled={!!createdMachine}
            {...locationError.control}
          />{locationError.message}
        </label>
        <button hidden={hideSubmit}
          className={`desk-button-primary min-h-11 ${focusRing}`}
          type="submit"
          disabled={create.isPending || !name.trim() || !!createdMachine}
        >
          {create.isPending ? t`Adding ${ph({ machineTypeName: machineType.name })}...` : createdMachine ? t`Machine created` : t`Add ${ph({ machineTypeName: machineType.name })}`}
        </button>
        {placed.general ? (
          <p role="alert" className="text-sm text-danger sm:col-span-2">{placed.general}</p>
        ) : null}
      </form>

      {createdMachine ? (
        <div className="grid gap-5 border-t border-line pt-4">
          {/* Focus moves here and reads it; an announcer copy would read it twice (aud-a11y-r2 F5). */}
          <p
            ref={confirmationRef}
            tabIndex={-1}
            className={`rounded-lg bg-success px-3 py-2 text-on-success ${focusRing}`}
          >
            {t`${ph({ createdMachineName: createdMachine.name })} was created. Photo and warranty details are optional.`}</p>

          <section className="grid gap-3">
            <h3 className="title-section">{t`Machine photo`}</h3>
            <ImageUploader
              endpoint={machineImageEndpoint(createdMachine.id)}
              currentUrl={createdMachine.image_url}
              label={t`Machine photo`}
              onChanged={() => { void refreshMachine(); }}
            />
          </section>

          <form
            className="grid gap-3"
            aria-labelledby={`machine-warranty-${createdMachine.id}`}
            onSubmit={(event) => { event.preventDefault(); if (!warranty.isPending && hasWarrantyDetails) warranty.mutate(createdMachine.id); }}
          >
            <h3 className="title-section" id={`machine-warranty-${createdMachine.id}`}>{t`Warranty`}</h3>
            <div className="grid gap-3 sm:grid-cols-2">
              <WarrantyField label={t`Purchased on`} type="date" value={warrantyForm.purchased_on}
                onChange={(value) => updateWarranty("purchased_on", value)} />
              <WarrantyField label={t`Warranty expires on`} type="date" value={warrantyForm.warranty_expires_on}
                onChange={(value) => updateWarranty("warranty_expires_on", value)} />
              <WarrantyField label={t`Vendor name`} value={warrantyForm.vendor_name} maxLength={200}
                onChange={(value) => updateWarranty("vendor_name", value)} />
              <WarrantyField label={t`Vendor contact`} value={warrantyForm.vendor_contact} maxLength={200}
                onChange={(value) => updateWarranty("vendor_contact", value)} />
            </div>
            <button className={`desk-button min-h-11 justify-self-start ${focusRing}`} type="submit"
              disabled={warranty.isPending || !hasWarrantyDetails}>
              {warranty.isPending ? <><BoxArt size={16} mono />{t`Saving warranty...`}</> : t`Save warranty`}
            </button>
            {warranty.isSuccess ? <p className="text-sm text-success-ink">{t`Warranty details saved.`}</p> : null}
            {warranty.error instanceof Error ? (
              <p className="text-sm text-danger" role="alert">
                {t`${ph({ createdMachineName: createdMachine.name })} is still created. Warranty details were not saved: ${ph({ errorMessage: warranty.error.message })}`}
              </p>
            ) : null}
          </form>

          <button hidden={hideSubmit} className={`desk-button-success min-h-11 justify-self-start ${focusRing}`} type="button" onClick={finish}>
            {t`Done`}</button>
        </div>
      ) : null}
    </section>
  );
}

function WarrantyField({ label, value, onChange, type = "text", maxLength }: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: "text" | "date";
  maxLength?: number;
}) {
  return (
    <label className="eyebrow grid gap-1">
      {label}
      <input className={`desk-input min-h-11 ${focusRing}`} type={type} value={value} maxLength={maxLength}
        onChange={(event) => onChange(event.target.value)} />
    </label>
  );
}
