import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { FlowLayout, type FlowStep } from "../../../components/layouts";
import { Field } from "../../../components/ui";
import { NumberTextInput } from "../../../components/ui/NumberTextInput";
import { shopMoney } from "../../shop/shopApi";
import { fetchSettings, staffShopError, staffShopKeys, validShopAmount } from "./staffShopApi";
import { closeCash, confirmCash, listCashSessions, openCash, type ShopCashSession } from "./staffShopOrdersApi";
import { isRetryable } from "../../../lib/api/errors";
import { useUnsavedForm } from "../../../lib/unsavedWork";

function varianceText(session: ShopCashSession) {
  const value = Number(session.variance ?? 0);
  const money = shopMoney(Math.abs(value), session.currency);
  return value === 0 ? t`Balanced` : value > 0 ? t`${money} over` : t`${money} short`;
}

/** Cash-up: open the drawer with a float, close it with the counted cash, and a second person confirms the count. */
export function ShopCashUp({ makerspaceId, canManage, unitLimited = false, onLeave }: {
  makerspaceId: number; canManage: boolean; unitLimited?: boolean; onLeave: () => void;
}) {
  const client = useQueryClient();
  const [float, setFloat] = useState("");
  const [counted, setCounted] = useState("");
  const [note, setNote] = useState("");
  useUnsavedForm([float, counted, note]);
  const [finished, setFinished] = useState<ShopCashSession | null>(null);
  const query = useQuery({ queryKey: staffShopKeys.cash(makerspaceId), queryFn: () => listCashSessions(makerspaceId) });
  // A drawer waiting for its second check blocks nobody (decision 2147): a new one can be opened beside it.
  const drawer = query.data?.results.find(row => row.status === "open") ?? null;
  // Of several waiting counts, show one this person may confirm, so an older one is not stuck behind a newer.
  const closing: (ShopCashSession & { may_confirm?: boolean })[] = query.data?.results.filter(row => row.status === "closing") ?? [];
  const waiting = closing.find(row => row.may_confirm) ?? closing[0] ?? null;
  const [view, setView] = useState<"check" | "drawer" | null>(null);
  const current = view === "check" ? waiting : view === "drawer" ? drawer : drawer ?? waiting;
  const settings = useQuery({ queryKey: staffShopKeys.settings(makerspaceId), queryFn: () => fetchSettings(makerspaceId),
    enabled: query.isSuccess && !current, retry: false });
  const failedRead = query.error ? query : !current && settings.error ? settings : null;
  const floatValid = validShopAmount(float, settings.data?.currency);
  const countValid = current !== null && validShopAmount(counted, current.currency);
  const settle = (session: ShopCashSession) => {
    if (session.status === "closed") setFinished(session);
    setView(null);
    // The next step, and the next drawer, start empty: nothing typed for one count may close another.
    setFloat("");
    setCounted("");
    setNote("");
    void client.invalidateQueries({ queryKey: staffShopKeys.cash(makerspaceId) });
  };
  const open = useMutation({ mutationFn: () => openCash(makerspaceId, float.trim()), onSuccess: settle });
  const close = useMutation({ mutationFn: () => closeCash(current!.id, counted.trim(), note.trim()), onSuccess: settle });
  const confirm = useMutation({ mutationFn: () => confirmCash(current!.id), onSuccess: settle });
  const step = !current ? "open" : current.status === "open" ? "count" : "confirm";
  const steps: FlowStep[] = [
    { key: "open", label: t`Open the drawer`, state: step === "open" ? "current" : "done" },
    { key: "count", label: t`Count the cash`, state: step === "count" ? "current" : step === "confirm" ? "done" : "todo" },
    { key: "confirm", label: t`Second person confirms`, state: step === "confirm" ? "current" : "todo" },
  ];
  const error = open.error ?? close.error ?? confirm.error;
  const money = (value: string | null | undefined) => shopMoney(value ?? 0, current?.currency ?? finished?.currency ?? settings.data?.currency ?? "");
  const other = step === "confirm"
    ? <button type="button" className="desk-button min-h-11 justify-self-start" onClick={() => setView("drawer")}>
      {drawer ? t({ id: "shop.cashUp.backToDrawer", message: "Back to the open drawer" })
        : t({ id: "shop.cashUp.openAnother", message: "Open a new drawer meanwhile" })}</button>
    : waiting ? <button type="button" className="desk-button min-h-11 justify-self-start" onClick={() => setView("check")}>
      {t({ id: "shop.cashUp.waitingCount", message: "A count is waiting for a second person" })}</button> : null;
  const work = step === "open" ? <div className="grid gap-4">
    <p>{t`Count the notes and coins you start the day with and enter the total.`}</p>
    <Field label={t`Opening float`}><NumberTextInput money currency={settings.data?.currency} className="desk-input min-h-11 tabular-nums" value={float} onChange={setFloat} /></Field>
    {other}
  </div> : current ? <div className="grid gap-4">
    <dl className="grid gap-2 sm:grid-cols-2">
      <div><dt className="text-sm text-muted">{t`Opening float`}</dt><dd className="text-lg font-semibold tabular-nums">{money(current.opening_float)}</dd></div>
      {/* A seller counts blind (decision 2146), and a role limited to one unit sees no totals of a colleague's drawer
          (decision 2342): the server leaves them out. */}
      {(current.status === "closing" ? current.expected_cash : current.expected_now) != null ? <div><dt className="text-sm text-muted">{t`Expected in the drawer now`}</dt>
        <dd className="text-lg font-semibold tabular-nums">{money(current.status === "closing" ? current.expected_cash : current.expected_now)}</dd></div> : null}
      {current.status === "closing" && current.counted_cash != null ? <>
        <div><dt className="text-sm text-muted">{t`Counted`}</dt><dd className="text-lg font-semibold tabular-nums">{money(current.counted_cash)}</dd></div>
        <div><dt className="text-sm text-muted">{t`Variance`}</dt><dd className="text-lg font-semibold tabular-nums">{varianceText(current)}</dd></div>
      </> : null}
    </dl>
    {current.status === "open" ? <>
      <Field label={t`Counted cash`} hint={t`Everything in the drawer, float included.`}><NumberTextInput money currency={current.currency}
        className="desk-input min-h-11 tabular-nums" value={counted} onChange={setCounted} /></Field>
      <Field label={t`Note (optional)`} hint={t`Explain any difference.`}><textarea className="desk-input" rows={2} value={note}
        onChange={event => setNote(event.target.value)} /></Field>
    </> : <p>{current.note ? <>{t`Note: ${ph({ note: current.note })}.`}{" "}</> : null}{t`A different staff member checks the count and confirms it.`}{canManage ? null : <>{" "}{t`You cannot confirm your own count.`}</>}</p>}
    {other}
  </div> : null;
  const next = step === "open"
    ? { label: t`Open the drawer`, onClick: () => open.mutate(), pending: open.isPending, disabled: !floatValid, disabledReason: floatValid ? undefined : t`Enter the opening float.` }
    : step === "count"
      ? { label: t`Close and record the count`, onClick: () => close.mutate(), pending: close.isPending, disabled: !countValid, disabledReason: countValid ? undefined : t`Enter the counted cash.` }
      : { label: t`Confirm the count`, onClick: () => confirm.mutate(), pending: confirm.isPending,
        disabled: unitLimited, disabledReason: unitLimited ? t`A shop manager of the whole space confirms this count.` : undefined };
  return <FlowLayout standalone={false} title={t`Cash-up`} subject={t`The front-desk cash drawer for shop sales.`} steps={steps} current={step}
    state={failedRead ? { status: "error", error: staffShopError(failedRead.error),
      onRetry: isRetryable(failedRead.error) ? () => { void failedRead.refetch(); } : undefined }
      : query.isPending || settings.isLoading ? { status: "loading" } : { status: "ready" }}
    work={work} footer={{ next }} onCancel={onLeave}
    error={error ? { size: "inline", tone: "danger", lead: staffShopError(error) } : undefined}
    result={finished ? { tone: Number(finished.variance ?? 0) === 0 ? "success" : "warn", title: t`Drawer closed`,
      summary: <p>{t`Expected ${ph({ expectedCash: money(finished.expected_cash) })}, counted ${ph({ countedCash: money(finished.counted_cash) })}: ${ph({ varianceText: varianceText(finished) })}.`}</p>,
      next: { label: t`Open a new drawer`, onClick: () => setFinished(null) } } : undefined} />;
}
