import { ph, t } from "@lingui/core/macro";
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorText, Field, Modal } from "../../../components/ui";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { formatMoney, formatPrice } from "../../../lib/money";
import { guestErrorText, guestKeys, guestStaffApi, personRef, type PersonRef, type PurchaseResult, type StaffInvited } from "../api";
import { useOperationId } from "../../staff/eventProgramme/useOperationId";
import { LogoLoader } from "../../../components/LogoLoader";
import { BoxArt } from "../../../components/BoxSpinner";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../../lib/unsavedWork";

type Mode = "issue" | "sell";
type PassInput = PersonRef & { day?: string; operation_id: string };
type Submission = { mode: "issue"; input: PassInput & { sponsor_id?: number } }
  | { mode: "sell"; input: PassInput & { product_id: number } };

/**
 * Staff issue a free pass (optionally on a member's behalf) or sell a day pass at the desk.
 * Someone of this space gets the pass at once; any other address is invited, and the answer never says whether it has
 * an account (decision 2292b). A priced day pass records the amount owed; staff settle it with a cash receipt under Payments.
 */
export function GuestPassIssueDialog({ makerspaceId, mode, onClose }: { makerspaceId: number; mode: Mode; onClose: () => void }) {
  const client = useQueryClient();
  const formId = useId();
  const [person, setPerson] = useState("");
  const [sponsor, setSponsor] = useState("");
  const [day, setDay] = useState("");
  const [productId, setProductId] = useState<number | null>(null);
  // One id per distinct request: a refused pass corrected and sent again is a new request (screens-07 F17).
  const operationFor = useOperationId();
  const [sold, setSold] = useState<PurchaseResult | null>(null);
  const [invited, setInvited] = useState<StaffInvited | null>(null);
  useUnsavedWork(!sold && !invited && [person, sponsor, day].some(Boolean));
  const products = useQuery({ queryKey: guestKeys.products(makerspaceId), queryFn: () => guestStaffApi.products(makerspaceId), enabled: mode === "sell" });
  const live = (products.data ?? []).filter((row) => row.is_active && !row.archived_at);
  const chosen = productId ?? live[0]?.id ?? null;
  const ref = personRef(person);
  const save = useMutation({
    mutationFn: async (submission: Submission) => {
      if (submission.mode === "sell") return guestStaffApi.sell(makerspaceId, submission.input);
      const result = await guestStaffApi.issue(makerspaceId, submission.input);
      return result && "invitation" in result ? result : null;
    },
    onSuccess: (result) => {
      void client.invalidateQueries({ queryKey: guestKeys.all(makerspaceId) });
      if (result && "invitation" in result) setInvited(result);
      else if (result) { setSold(result); void client.invalidateQueries({ queryKey: ["payments", makerspaceId] }); } else onClose();
    },
  });
  const submit = () => {
    if (!ref || save.isPending) return;
    const input = { ...ref, ...(day ? { day } : {}) };
    if (mode === "sell") {
      if (chosen) save.mutate({ mode, input: { ...input, operation_id: operationFor([mode, input, chosen]), product_id: chosen } });
      return;
    }
    const sponsorId = sponsor.trim();
    const extra = /^\d+$/.test(sponsorId) ? { sponsor_id: Number(sponsorId) } : {};
    save.mutate({ mode, input: { ...input, operation_id: operationFor([mode, input, extra]), ...extra } });
  };
  const attempted = save.variables;
  const errors = placeFieldErrors(save.error, ["holder_email", "holder_id", "sponsor_id", "product_id", "day"],
    save.error ? guestErrorText(save.error) : "");
  const title = mode === "sell" ? t`Sell a day pass` : t`Issue a guest pass`;
  if (invited) {
    return <Modal open title={title} onClose={onClose} footer={<button type="button" className="desk-button-primary" onClick={onClose}>{t`Done`}</button>}>
      <LiveStatus as="div" className="grid gap-2 text-sm">
        <p className="font-semibold text-ink [overflow-wrap:anywhere]">{t`Invited: ${ph({ address: invited.invitation.email })}`}</p>
        <p className="text-muted">{invited.detail}</p>
      </LiveStatus>
    </Modal>;
  }
  if (sold) {
    return <Modal open title={title} onClose={onClose} footer={<button type="button" className="desk-button-primary" onClick={onClose}>{t`Done`}</button>}>
      <LiveStatus as="div" className="grid gap-2 text-sm">
        <p className="font-semibold text-ink">{t`Day pass recorded.`}</p>
        {sold.payment_id && Number(sold.amount) > 0
          ? <p className="text-muted">{t`${ph({ soldAmount: formatMoney(sold.amount, sold.currency) })} is owed. Take payment and record it with a receipt under Payments; the pass goes live once it is paid or waived.`}</p>
          : <p className="text-muted">{t`This pass is free and live for the day.`}</p>}
      </LiveStatus>
    </Modal>;
  }
  return <Modal open title={title} busy={save.isPending} onClose={onClose} footer={<div className="flex flex-wrap justify-end gap-2">
    <button type="button" className="desk-button" disabled={save.isPending} onClick={onClose}>{t`Cancel`}</button>
    <button type="submit" form={formId} className="desk-button-primary" disabled={!ref || save.isPending || (mode === "sell" && !chosen)}>
      {save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : mode === "sell" ? t`Record sale` : t`Issue pass`}</button>
  </div>}>
    <form id={formId} className="grid gap-4" onSubmit={event => { event.preventDefault(); submit(); }}>
      <p className="text-sm text-muted">{t`A pass is a dated permit. It is never a membership and the guest gets no member card.`}</p>
      <Field label={t`Guest's e-mail or account number`} error={errors.on("holder_email") ?? errors.on("holder_id")} hint={t`Someone this space already knows gets the pass at once. Any other e-mail address is invited: the person signs in with it and accepts. If they stand at the desk without an account, add a walk-in from Direct handout.`}>
        <input className="desk-input" autoComplete="off" value={person} disabled={save.isPending} onChange={(event) => { save.reset(); setPerson(event.target.value); }} />
      </Field>
      {mode === "issue" ? <Field label={t`Sponsoring member's account number (optional)`} error={errors.on("sponsor_id")} hint={t`Leave blank for a pass from the space itself.`}>
        <input className="desk-input" inputMode="numeric" value={sponsor} disabled={save.isPending} onChange={(event) => { save.reset(); setSponsor(event.target.value.replace(/\D/g, "")); }} />
      </Field> : null}
      {mode === "sell" ? <Field label={t`Day pass`} error={errors.on("product_id")}>
        {products.isLoading ? <LogoLoader label={t`Loading day passes…`} size={48} className="min-h-16 py-3" />
          : live.length ? <select className="desk-input" value={chosen ?? ""} disabled={save.isPending} onChange={(event) => { save.reset(); setProductId(Number(event.target.value)); }}>
            {live.map((row) => <option key={row.id} value={row.id}>{`${row.name} · ${formatPrice(row.amount, row.currency)}`}</option>)}
          </select> : <p className="text-sm text-muted">{t`No day passes are on sale. Add one under Settings › Guest passes.`}</p>}
      </Field> : null}
      <Field label={t`Day`} error={errors.on("day")} hint={t`Leave blank for today.`}>
        <input className="desk-input" type="date" value={day} disabled={save.isPending} onChange={(event) => { save.reset(); setDay(event.target.value); }} />
      </Field>
      {products.error ? <ErrorText message={guestErrorText(products.error)}
        onRetry={isRetryable(products.error) ? () => void products.refetch() : undefined} /> : null}
      {errors.general ? <ErrorText message={errors.general}
        onRetry={save.error && isRetryable(save.error) && attempted ? () => save.mutate(attempted) : undefined} /> : null}
    </form>
  </Modal>;
}
