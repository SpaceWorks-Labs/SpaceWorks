import { ph, t } from "@lingui/core/macro";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useContext, useId } from "react";

import { ActionControl, StatusPill } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import { parseIntegerDraft } from "../../lib/integerDraft";
import { passLastDay } from "../guestPasses/labels";
import { StaffListContext } from "./StaffListContext";
import { EvidenceUpload } from "./panels/EvidenceUpload";
import { QuantityStepper } from "./QuantityStepper";
import { WalkInMemberForm } from "./WalkInMemberForm";
import { BorrowerPicker, ProductSearchPicker, useBorrower } from "./handover/LoanPickers";
import { ContainerSearchPicker, type ContainerPick } from "./panels/SearchPickers";
import type {
  DirectLoanMember,
  LineDraft,
  ProductOption,
  ScannedPayload,
} from "./DirectLoansTypes";

/** "Guest pass until <date>" for a guest-pass borrower, or null for a member. */
export function guestPassLabel(member: DirectLoanMember, timeZone?: string): string | null {
  if (!member.is_guest_pass) return null;
  // The last day the pass covers, on the space's calendar (space-clock-r2 F5).
  return member.pass_valid_until ? t`Guest pass until ${ph({ passValidUntil: passLastDay(member.pass_valid_until, timeZone) })}` : t`Guest pass`;
}

/** Picker text: a guest is marked in the option itself, since an <option> cannot hold a pill. */
export function borrowerOptionLabel(member: DirectLoanMember, timeZone?: string): string {
  const name = member.display_name || member.username;
  const guest = guestPassLabel(member, timeZone);
  return guest ? `${name} · ${guest}` : name;
}

export function DirectLoanBorrowerFields({ makerspaceId, borrowerId, onBorrowerIdChange }: {
  makerspaceId: number;
  borrowerId: string;
  onBorrowerIdChange: (value: string) => void;
}) {
  const member = useBorrower(makerspaceId, borrowerId);
  return (
    <>
      <BorrowerPicker makerspaceId={makerspaceId} label={t`Borrowing member`} value={borrowerId} onChange={(userId) => onBorrowerIdChange(userId)} />
      <DirectLoanBorrowerExtras key={borrowerId} makerspaceId={makerspaceId} member={member} onBorrowerIdChange={onBorrowerIdChange} />
    </>
  );
}

/**
 * The counter's borrower extras: record a waiver the member accepted in person, or name a walk-in
 * so the handout can be recorded against them. Key it by borrower so a recorded waiver resets.
 */
export function DirectLoanBorrowerExtras({ makerspaceId, member, onBorrowerIdChange }: {
  makerspaceId: number; member?: DirectLoanMember; onBorrowerIdChange: (value: string) => void;
}) {
  const queryClient = useQueryClient();
  const zone = useContext(StaffListContext).makerspace?.timezone;
  const guest = member ? guestPassLabel(member, zone) : null;
  const witnessWaiver = useMutation({
    mutationFn: () => {
      if (!member || member.membership_id === null) throw new Error(t`Select a member first.`);
      return staffRequest(`/admin/memberships/${member.membership_id}/waiver/witness`, { method: "POST", body: JSON.stringify({}) });
    },
    onSuccess: () => Promise.all([
      queryClient.invalidateQueries({ queryKey: ["members", makerspaceId] }),
      queryClient.invalidateQueries({ queryKey: ["direct-loan-members", makerspaceId] }),
    ]),
  });
  return (
    <>
      {guest ? <div className="mt-2"><StatusPill tone="info" label={guest} /></div> : null}
      {member && member.membership_id !== null ? (
        member.waiver_current ? <p className="mt-2 text-sm text-muted">{t`This member has accepted the current waiver.`}</p>
          : <div className="mt-2"><ActionControl action={{ label: t`Record witnessed waiver acceptance`, disabled: witnessWaiver.isPending, onClick: () => witnessWaiver.mutate(),
            confirm: { title: t`Did ${ph({ name: member.display_name || member.username })} accept the waiver in front of you?`,
              message: t`This records you as the witness that they accepted this space's current waiver. It is kept as evidence and cannot be undone here.`, confirmLabel: t`Record acceptance` } }} /></div>
      ) : null}
      {witnessWaiver.isSuccess ? <p className="mt-2 text-sm text-success-ink">{t`Waiver acceptance recorded.`}</p> : null}
      {witnessWaiver.error ? <p className="mt-2 text-sm text-danger">{witnessWaiver.error.message}</p> : null}
      <WalkInMemberForm makerspaceId={makerspaceId} onCreated={(userId) => onBorrowerIdChange(String(userId))} />
    </>
  );
}

export function DirectLoanContainerField({ makerspaceId, containerId, onContainerChange, scanError, onScanClick }: {
  makerspaceId: number;
  containerId: string;
  onContainerChange: (id: string, container: ContainerPick | null) => void;
  scanError: string;
  onScanClick: () => void;
}) {
  // UX-PRO-FIX-2 R3: search the space's active containers on the server instead of a select of all of them.
  return (
    <div className="mt-4 grid gap-2">
      <div className="flex flex-col gap-2 md:flex-row md:items-end">
        <div className="min-w-0 flex-1"><ContainerSearchPicker makerspaceId={makerspaceId} label={t`Container (optional)`} activeOnly
          value={containerId} onChange={onContainerChange} /></div>
        <button type="button" className="desk-button" onClick={onScanClick}>{t`Scan container`}</button>
      </div>
      {scanError ? <p className="text-sm text-danger">{scanError}</p> : null}
    </div>
  );
}

export function DirectLoanItemLines({
  lineRows,
  makerspaceId,
  productById,
  onAdd,
  onUpdate,
  onPick,
  onRemove,
}: {
  lineRows: LineDraft[];
  makerspaceId: number;
  productById: Map<number, ProductOption>;
  onAdd: () => void;
  onUpdate: (key: number, patch: Partial<LineDraft>) => void;
  /** A product chosen in a line's server-search picker (UX-PRO R1), or null when cleared. */
  onPick: (key: number, product: ProductOption | null) => void;
  onRemove: (key: number) => void;
}) {
  const ids = useId();
  return (
    <div className="@container mt-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
        <h3 className="title-section">{t`Items`}</h3>
        <button className="desk-button" type="button" onClick={onAdd}>{t`Add item`}</button>
      </div>
      <div className="grid gap-2">
        {lineRows.map((line, index) => {
          const selectedLineProduct = productById.get(Number(line.productId));
          const selectedIndividual = selectedLineProduct?.tracking_mode === "individual";
          const problem = selectedLineProduct && !selectedIndividual ? parseIntegerDraft(line.quantity, 1).error : null;
          return (
            <div key={line.key} className="grid gap-2 @xl:grid-cols-[minmax(0,1fr)_auto_auto] @xl:items-center">
              <ProductSearchPicker makerspaceId={makerspaceId} label={lineRows.length > 1 ? t`Product ${ph({ number: index + 1 })}` : t`Product`} value={selectedLineProduct ?? null}
                onChange={(product) => onPick(line.key, product)} />
              <QuantityStepper aria-label={t`Quantity`} aria-invalid={problem ? true : undefined} aria-describedby={problem ? `${ids}-${line.key}` : undefined} label={t`quantity`} min={1} value={line.quantity} disabled={selectedIndividual} onValueChange={(value) => onUpdate(line.key, { quantity: value })} />
              <button className="desk-button" type="button" aria-label={t`Remove ${ph({ item: selectedLineProduct?.name ?? t`item ${ph({ number: index + 1 })}` })}`} onClick={() => onRemove(line.key)}>{t`Remove`}</button>
              {selectedLineProduct ? <p className="text-xs text-muted @xl:col-span-3">{selectedIndividual ? t`Individual | scan unit QR` : t`Count`}</p> : null}
              {problem ? <p id={`${ids}-${line.key}`} className="text-xs text-danger @xl:col-span-3">{problem}</p> : null}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function DirectLoanQrSection({
  scanned,
  qrPayloads,
  onOpenScanner,
  onRemoveScanned,
  onQrPayloadsChange,
}: {
  scanned: ScannedPayload[];
  qrPayloads: string;
  onOpenScanner: () => void;
  onRemoveScanned: (payload: string) => void;
  onQrPayloadsChange: (value: string) => void;
}) {
  return (
    <>
      <div className="mt-4">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
          <h3 className="title-section">{t`QR payloads`}</h3>
          <button className="desk-button" type="button" onClick={onOpenScanner}>{t`Scan QR`}</button>
        </div>
        {scanned.length ? (
          <div className="mb-3 flex flex-wrap gap-2">
            {scanned.map((item) => (
              <span key={item.payload} className="inline-flex min-w-0 max-w-full items-center gap-2 rounded-md border border-line bg-surface px-3 py-1 text-sm text-ink [overflow-wrap:anywhere]">
                {item.label}
                <button className="desk-button-ghost px-2 text-danger" type="button" aria-label={t`Remove ${ph({ item: item.label })}`} onClick={() => onRemoveScanned(item.payload)}>{t`Remove`}</button>
              </span>
            ))}
          </div>
        ) : null}
      </div>
      <textarea
        aria-label={t`QR payloads`}
        className="desk-input mt-3 h-24 w-full"
        placeholder={t`Optional QR payloads, one per line`}
        value={qrPayloads}
        onChange={(e) => onQrPayloadsChange(e.target.value)}
      />
    </>
  );
}

export function DirectLoanIssueEvidence({
  uploadKey,
  makerspaceId,
  disabled,
  onUploaded,
  remark,
  onRemarkChange,
}: {
  uploadKey: number;
  makerspaceId: number;
  disabled: boolean;
  onUploaded: (evidenceId: number | null) => void;
  remark: string;
  onRemarkChange: (value: string) => void;
}) {
  return (
    <div className="@container mt-4"><div className="grid gap-3 @2xl:grid-cols-2">
      <EvidenceUpload
        key={uploadKey}
        makerspaceId={makerspaceId}
        evidenceType="issue"
        disabled={disabled}
        onUploaded={onUploaded}
      />
      <label className="block">
        <span className="eyebrow mb-1 block">
          {t`Issue remark`}</span>
        <textarea
          className="desk-input min-h-20 w-full"
          value={remark}
          onChange={(event) => onRemarkChange(event.target.value)}
        />
      </label>
    </div></div>
  );
}
