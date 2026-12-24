import { Trans } from "@lingui/react/macro";
import { ph, t } from "@lingui/core/macro";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { LogoLoader } from "../../../components/LogoLoader";
import { Callout, DangerZone, EmptyState, ErrorBlock, RelativeTime } from "../../../components/ui";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { PagePager } from "../../../components/ui/PagePager";
import { usePaginatedQuery } from "../../../lib/usePaginatedQuery";
import { ForceReopenSource, ifServerComesBack } from "../ForceReopenSource";
import { useMigrationConfirmation } from "../MigrationConfirmation";
import { healthKey } from "../platformSpaces/spacesApi";
import {
  getMoveReceipt, recoverSource, spaceMovesPath, tenantMigrationKeys, type ReceiptEnvelope, type SpaceMove,
} from "../tenantMigrationApi";
import { ErrorText, parseReceipt, ReceiptOutput } from "../tenantMigrationUi";

/**
 * Data & recovery › Moved spaces: the way back to a move once its space has left the console (screens-01b F1).
 * The server lists its own moves and gives the stored receipt; nothing here signs again (screens-01b-r2 F3).
 */
export function MovedSpacesSection({ hideEmpty = false }: { hideEmpty?: boolean }) {
  const moved = usePaginatedQuery<SpaceMove>({ key: [...tenantMigrationKeys.movedOut], path: spaceMovesPath });
  if (hideEmpty && !moved.count && !moved.isError) return null;
  return <div className="grid min-w-0 gap-4 py-5">
    <p className="text-sm text-muted">{t`Spaces that moved from here to another server. Get the switch-over receipt again, or bring a space back after the new server aborted its import.`}</p>
    {moved.isLoading ? <LogoLoader label={t`Loading moved spaces…`} size={48} className="min-h-16 py-3" />
      : moved.isError ? <ErrorBlock error={moved.error} resource={t`moved spaces`} onRetry={() => { void moved.refetch(); }} />
      : !moved.count ? <EmptyState message={t`No space has moved to another server.`} />
      : <>{moved.results.map(move => <MovedSpaceCard key={move.id} move={move} />)}
        <PagePager page={moved.page} setPage={moved.setPage} count={moved.count} disabled={moved.isFetching} /></>}
  </div>;
}

function MovedSpaceCard({ move }: { move: SpaceMove }) {
  const { id, name } = move.makerspace;
  const client = useQueryClient();
  const [abortText, setAbortText] = useState("");
  const [confirm, confirmation] = useMigrationConfirmation();
  const abortReceipt = parseReceipt(abortText);
  const reopened = () => {
    void client.invalidateQueries({ queryKey: ["staff", "makerspaces"] });
    void client.invalidateQueries({ queryKey: healthKey });
    void client.invalidateQueries({ queryKey: tenantMigrationKeys.movedOut });
  };
  const receipt = useMutation({ mutationFn: () => getMoveReceipt(move.id) });
  const recover = useMutation({
    mutationFn: (proof: ReceiptEnvelope) => recoverSource(id, move.pairing_id, { receipt: proof }),
    onSuccess: () => reopened(),
  });
  return <article className="min-w-0 rounded-md border border-line bg-surface p-3">
    <h3 className="font-semibold text-ink">{name}</h3>
    <p className="mt-1 break-all text-xs text-muted">{t`Migration ${ph({ migrationId: move.migration_id })} · archive ${ph({ archiveDigest: move.archive_digest })}`}</p>
    <p className="mt-1 text-sm text-muted"><Trans>Moved <RelativeTime date={move.migrated_out_at} inline /></Trans>
      {move.reopened_at ? <> · <Trans>Opened again here <RelativeTime date={move.reopened_at} inline /></Trans></> : null}</p>
    {recover.isSuccess ? <LiveStatus className="mt-3 text-sm text-success-ink">{t`${ph({ spaceName: name })} is open again on this server.`}</LiveStatus> : <>
      {move.reopened_at ? null : <><button className="desk-button mt-3" type="button" disabled={receipt.isPending} onClick={() => receipt.mutate()}>
        {receipt.isPending ? t`Getting the receipt…` : t`Get the switch-over receipt`}</button>
      <ErrorText error={receipt.error} />
      <ReceiptOutput label={t`Source switch-over receipt — transfer to target`} receipt={receipt.data?.receipt} fileName={`switch-over-receipt-${id}.json`} /></>}
      {move.reopened_without_receipt ? <div className="mt-3"><Callout size="inline" tone="warn" lead={t`Opened again without a receipt.`} body={ifServerComesBack()} /></div> : null}
      {move.can_recover ? <><label className="mt-3 block text-sm text-ink">{t`Target ABORTED receipt (only for recovery after target abort)`}
        <textarea className="desk-input mt-1 min-h-24 w-full code-text text-base md:text-xs" value={abortText} onChange={event => setAbortText(event.target.value)} /></label>
      <DangerZone title={t`Recover source ${name}`} consequence={t`Recover only after the target is ABORTED and its signed receipt is available.`}
        action={{ label: t`Recover source ${name}`, disabled: !abortReceipt, disabledReason: t`Paste a valid signed target ABORTED receipt first.`,
          pending: recover.isPending, pendingLabel: t`Recovering source…`,
          onClick: () => { if (abortReceipt) confirm({ title: t`Recover source ${name}`, name, consequence: t`Recover only after the target is ABORTED.`, onConfirm: () => recover.mutate(abortReceipt) }); } }} />
      <ErrorText error={recover.error} field="receipt" />
      <ForceReopenSource makerspaceId={id} pairingId={move.pairing_id} spaceName={name} onReopened={reopened} /></> : null}
    </>}
    {confirmation}
  </article>;
}
