import { ph, plural, t } from "@lingui/core/macro";
import type { Key } from "react";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ErrorText, Field, Modal } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { staffRequest } from "../../../lib/api";
import { isRetryable } from "../../../lib/api/errors";
import { collectPublicPages } from "../../../lib/collectPublicPages";
import type { PaginatedResponse } from "../../../types/inventory";

type Batch = { id: number; title: string; status: string };
type BulkResult = { added: number; skipped: { product_id: number; code: string }[] };
const NEW = "new";

/** Inventory bulk bar: add every selected item to one label batch in a single call
 *  (persona-fx-lending F6), instead of picking 400 tools one by one in QR labels. */
export function useBulkLabelBatch({ makerspaceId, selectedIds, enabled }: { makerspaceId: number; selectedIds: Key[]; enabled: boolean }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [target, setTarget] = useState("");
  const [title, setTitle] = useState("");
  /** The batch a failed attempt already created, kept until it is filled, also when the dialog was closed: a retry fills that one instead of making a twin (screens-02b F23, r2 F8). */
  const [created, setCreated] = useState<{ space: number; title: string; batch: Batch } | null>(null);
  const path = `/admin/makerspace/${makerspaceId}/qr-print-batches`;
  const batches = useQuery({ queryKey: ["qr-batches", makerspaceId, "all"], enabled: open,
    queryFn: () => collectPublicPages(page => staffRequest<PaginatedResponse<Batch>>(page === 1 ? path : `${path}?page=${page}`)) });
  const drafts = (batches.data ?? []).filter(batch => batch.status === "draft");
  const chosen = target || (drafts[0] ? String(drafts[0].id) : NEW);
  const add = useMutation({
    mutationFn: async () => {
      const wanted = title.trim();
      const makeBatch = async () => {
        if (created?.space === makerspaceId && created.title === wanted) return created.batch;
        const made = await staffRequest<Batch>(path, { method: "POST", body: JSON.stringify({ title: wanted }) });
        setCreated({ space: makerspaceId, title: wanted, batch: made });
        setTarget(NEW); // The reloaded list may start with another draft; the person's choice stays.
        void queryClient.invalidateQueries({ queryKey: ["qr-batches", makerspaceId] });
        return made;
      };
      const batch = chosen === NEW ? await makeBatch() : drafts.find(row => String(row.id) === chosen)!;
      const result = await staffRequest<BulkResult>(`/admin/qr-print-batches/${batch.id}/items/bulk`, {
        method: "POST", body: JSON.stringify({ product_ids: selectedIds.map(Number) }) });
      return { batch, result };
    },
    onSuccess: ({ batch, result }) => {
      setOpen(false); setTarget(""); setTitle(""); setCreated(null);
      queryClient.invalidateQueries({ queryKey: ["qr-batches", makerspaceId] });
      queryClient.invalidateQueries({ queryKey: ["qr-batch", batch.id] });
      toast(result.skipped.length
        ? t`${plural(ph({ added: result.added }), { one: "# label", other: "# labels" })} added to ${ph({ batchTitle: batch.title })}. ${plural(ph({ skippedCount: result.skipped.length }), { one: "# item is tracked as units: print its unit labels in QR labels.", other: "# items are tracked as units: print their unit labels in QR labels." })}`
        : t`${plural(ph({ added: result.added }), { one: "# label", other: "# labels" })} added to ${ph({ batchTitle: batch.title })}.`);
    },
  });
  const blocked = chosen === NEW && !title.trim();
  return {
    actions: enabled ? [{ label: t`Add to label batch`, pending: add.isPending, onClick: () => { add.reset(); setOpen(true); } }] : [],
    dialog: <Modal open={open} onClose={() => { if (!add.isPending) setOpen(false); }}
      title={plural(ph({ selectedIdsCount: selectedIds.length }), { one: "Add # item to a label batch", other: "Add # items to a label batch" })}
      footer={<div className="desk-actions flex flex-wrap justify-end gap-2">
        <button className="desk-button-ghost" type="button" disabled={add.isPending} onClick={() => setOpen(false)}>{t`Cancel`}</button>
        <button className="desk-button-primary" type="button" disabled={add.isPending || blocked || !batches.data} onClick={() => add.mutate()}>{add.isPending ? t`Adding…` : t`Add labels`}</button>
      </div>}>
      <div className="grid gap-3">
        {batches.isError ? <ErrorText message={batches.error.message} onRetry={isRetryable(batches.error) ? () => { void batches.refetch(); } : undefined} /> : null}
        <Field label={t`Label batch`}><select className="desk-input w-full" value={chosen} onChange={event => setTarget(event.target.value)}>
          {drafts.map(batch => <option key={batch.id} value={batch.id}>{batch.title}</option>)}
          <option value={NEW}>{t`New batch…`}</option>
        </select></Field>
        {chosen === NEW ? <Field label={t`New batch title`}><input className="desk-input w-full" value={title} onChange={event => setTitle(event.target.value)} /></Field> : null}
        <p className="text-sm text-muted">{t`Items tracked as individual units are skipped; print their unit labels from QR labels.`}</p>
        <ErrorText message={add.error?.message} />
      </div>
    </Modal>,
  };
}
