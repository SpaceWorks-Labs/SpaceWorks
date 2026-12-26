import { ph, t } from "@lingui/core/macro";
import { toast, toastSession } from "../../../components/ui/toastStore";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ListLayout } from "../../../components/layouts";
import { ConfirmDialog, ErrorText, ListRow, OverflowMenu, StatusPill } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { invalidateInventoryViews } from "../queryInvalidation";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { inventoryQueryState } from "./inventoryPresentation";
import { QuantityStepper } from "../QuantityStepper";
import { typedNumberOrNaN } from "../../../lib/typedNumber";
import { type Makerspace, useStaffGet } from "./shared";
import type { ProblemReportsNav } from "./ProblemReportsQueue";
import { inventoryRefusalText } from "./inventoryRefusals";
import { isStaleCount, LostStockAnswer, useLostStockAnswers } from "./lostStockAnswer";
import { tellStockElsewhere } from "./stockNotice";
import { RouteLink } from "../../../components/ui/RouteLink";
import { useCrossLink } from "../crossLinks/staffHref";

type ShelfItem = { id: number; name: string; needs_fix_quantity: number; available_quantity: number; total_quantity: number; is_archived?: boolean; tracking_mode?: string };
export function NeedsFixShelf({ makerspace, nav = {} }: { makerspace: Makerspace; nav?: ProblemReportsNav }) {
  const client = useQueryClient();
  // DRF pages at 24: without a pager the 25th broken product is invisible (UI audit P2-10).
  const [page, setPage] = useState(1);
  const shelf = useStaffGet<{ count?: number; results: ShelfItem[] }>(["needs-fix-shelf", makerspace.id, page], `/admin/inventory/needs-fix?makerspace=${makerspace.id}${page > 1 ? `&page=${page}` : ""}`);
  const leaving = useStepBackPage(shelf, page, setPage);
  const [qty, setQty] = useState<Record<number, string>>({});
  const [scrapId, setScrapId] = useState<number | null>(null);
  const send = useLostStockAnswers<ShelfItem>(makerspace.id);
  const onScreen = useRef(true);
  useEffect(() => { onScreen.current = true; return () => { onScreen.current = false; }; }, []);
  const act = useMutation({
    onMutate: () => toastSession(),
    mutationFn: ({ item, action, quantity }: { item: ShelfItem; action: "repair" | "scrap"; quantity: number }) => send({ id: item.id, name: item.name,
      change: action === "repair" ? t`Repair ${ph({ quantity })}` : t`Scrap ${ph({ quantity })}`,
      seen: { available_quantity: item.available_quantity, needs_fix_quantity: item.needs_fix_quantity },
      delta: { available_quantity: action === "repair" ? quantity : 0, needs_fix_quantity: -quantity },
      post: expected => staffRequest<ShelfItem>(`/admin/inventory/${item.id}/needs-fix`, {
        method: "POST", body: JSON.stringify({ action, quantity,
          expected_available: expected.available_quantity, expected_needs_fix: expected.needs_fix_quantity }),
      }) }),
    onSuccess: ({ saved }, variables, session) => {
      setScrapId(null);
      const { item } = variables;
      // After a lost answer the field stays empty: the remaining units must not be one more press away.
      setQty(({ [item.id]: _done, ...rest }) => saved ? { ...rest, [item.id]: "" } : rest);
      if (session === toastSession()) toast(saved ?? (variables.action === "repair" ? (item?.name ? t`${ph({ variablesQuantity: variables.quantity })} × ${ph({ name: item.name })} back in stock.` : t`${ph({ variablesQuantity: variables.quantity })} × Item back in stock.`) : t`Units scrapped.`));
      invalidateInventoryViews(client, makerspace.id, makerspace.slug);
    },
    // screens-02a-r2 F1: load the new counts before the refusal is shown, so the next press sends them.
    onError: (error, { item, quantity: pressed }, session) => {
      if (!onScreen.current) tellStockElsewhere(error, item.name, session);
      const lost = error instanceof LostStockAnswer;
      // The amount must not follow the row while the change may be saved, and must be typed again once the numbers moved.
      if (lost) setQty(current => ({ ...current, [item.id]: error.now ? "" : String(pressed) }));
      return lost || isStaleCount(error) ? invalidateInventoryViews(client, makerspace.id, makerspace.slug) : undefined;
    },
  });
  const rows = shelf.data?.results ?? [];
  const link = useCrossLink();
  const quantity = (item: ShelfItem) => typedNumberOrNaN(qty[item.id] ?? String(item.needs_fix_quantity)); // NaN is refused by valid()
  const valid = (item: ShelfItem) => Number.isInteger(quantity(item)) && quantity(item) >= 1 && quantity(item) <= item.needs_fix_quantity;
  // Always the row as it is now. When it left the shelf, or holds less than was typed, the dialog closes and the page says why.
  const scrapRow = rows.find(item => item.id === scrapId);
  const scrapTarget = scrapRow && valid(scrapRow) ? scrapRow : null;
  const scrapGone = scrapId !== null && !scrapTarget && !act.isPending;
  useEffect(() => { if (scrapGone) setScrapId(null); }, [scrapGone]);
  const run = (item: ShelfItem, action: "repair" | "scrap") => { if (valid(item)) act.mutate({ item, action, quantity: quantity(item) }); };
  return <ListLayout header={{ title: t`Repair shelf`, subtitle: t`Units returned broken. Repair them back into stock, or scrap them.` }} {...nav}
    state={leaving ? { status: "loading" } : inventoryQueryState(shelf, "the repair shelf")} isEmpty={!rows.length}
    pagination={{ page, pageSize: 24, count: shelf.data?.count ?? 0, onChange: setPage, query: null }}
    empty={{ message: t`Nothing on the shelf. Broken returns land here for repair.` }}
    // Paged: "Products affected" is the server's total; the unit sum only covers the rows on this page.
    stats={[{ label: (shelf.data?.count ?? rows.length) > rows.length ? t`Units to fix on this page` : t`Units to fix`, value: rows.reduce((sum, item) => sum + item.needs_fix_quantity, 0) },
      { label: t`Products affected`, value: shelf.data?.count ?? rows.length }]}
    body={{ kind: "rows", rows: rows.map(item => <ListRow key={item.id} title={item.name}
      identity={{ kind: "icon", icon: "Wrench", tone: "warn" }} meta={<>{t`${ph({ availableQuantity: item.available_quantity })} available · ${ph({ totalQuantity: item.total_quantity })} total`} {item.is_archived ? <StatusPill label={t`Archived`} /> : null}</>}
      // UI-EDIT-A (FLOW-LEND break 2): an individually tracked item is repaired unit by unit; a count action is refused (409).
      right={item.tracking_mode === "individual" ? <div className="flex flex-wrap items-center gap-3"><StatusPill tone="warn" label={t`${ph({ needsFixQuantity: item.needs_fix_quantity })} to fix`} />
        <span className="text-sm text-muted">{t`Tracked per unit: fix each unit from the item.`}</span>
        {link("inventory", { item: item.id }) ? <RouteLink className="desk-button min-h-11" href={link("inventory", { item: item.id })!}>{t`Open units`}</RouteLink> : null}</div>
      : <div className="flex flex-wrap items-end gap-3"><StatusPill tone="warn" label={t`${ph({ needsFixQuantity: item.needs_fix_quantity })} to fix`} />
        <label className="grid gap-1 text-sm">{t`Quantity`}<QuantityStepper label={t`quantity`} min={1} max={item.needs_fix_quantity}
          value={qty[item.id] ?? String(item.needs_fix_quantity)} onValueChange={value => setQty(current => ({ ...current, [item.id]: value }))} /></label>
        <button className="desk-button self-end" disabled={act.isPending || !valid(item)} onClick={() => run(item, "repair")}>{act.isPending && act.variables?.item.id === item.id ? t`Repairing…` : t`Repaired`}</button>
        <OverflowMenu label={t`Actions for ${ph({ name: item.name })}`} actions={[{ label: t`Scrap`, confirms: true, tone: "danger", onClick: () => { act.reset(); setScrapId(item.id); }, disabled: act.isPending || !valid(item), disabledReason: act.isPending || !valid(item) ? t`Choose an eligible quantity.` : undefined }]} />
      </div>} />) }}
    detail={<><ErrorText message={scrapTarget || !act.error ? undefined
      : act.error instanceof LostStockAnswer ? act.error.message : `${act.variables.item.name}: ${inventoryRefusalText(act.error)}`} />
      <ConfirmDialog open={Boolean(scrapTarget)} title={scrapTarget ? t`Scrap ${ph({ quantity: quantity(scrapTarget) })} × ${ph({ scrapTargetName: scrapTarget.name })}?` : t`Scrap units?`}
        message={t`They're removed from inventory for good.`} confirmLabel={t`Scrap`} tone="danger" pending={act.isPending} error={act.error ? new Error(inventoryRefusalText(act.error)) : undefined}
        onCancel={() => { setScrapId(null); act.reset(); }} onConfirm={() => { if (scrapTarget) run(scrapTarget, "scrap"); }} /></>} />;
}
