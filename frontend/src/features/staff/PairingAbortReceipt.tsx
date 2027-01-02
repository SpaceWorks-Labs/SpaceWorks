import { ph, t } from "@lingui/core/macro";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { DangerZone } from "../../components/ui";
import { useMigrationConfirmation } from "./MigrationConfirmation";
import { abortTarget, getTargetReceipt, tenantMigrationKeys, type Pairing } from "./tenantMigrationApi";
import { AbortReceiptOutput, ErrorText } from "./tenantMigrationUi";

/**
 * A linked server pair whose import is not listed here any more. The old server still needs the
 * signed abort receipt before it can open the space again (backend-B07-r3 F3).
 */
export function PairingAbortReceipt({ pairing }: { pairing: Pairing }) {
  const client = useQueryClient();
  const [confirm, confirmation] = useMigrationConfirmation();
  const sign = useMutation({
    mutationFn: () => abortTarget(pairing.migration_id, pairing.id),
    onSuccess: () => client.invalidateQueries({ queryKey: tenantMigrationKeys.pairings }),
  });
  const stored = useMutation({ mutationFn: () => getTargetReceipt(pairing.migration_id, pairing.id) });
  const receipt = sign.data?.receipt ?? stored.data?.receipt;
  const title = t`Sign the abort receipt`;
  return <article className="rounded-md border border-line bg-surface p-3">
    <p className="font-semibold text-ink">{t`This import is no longer listed here`}</p>
    <p className="mt-1 break-all text-xs text-muted">{t`Migration ${ph({ migrationId: pairing.migration_id })} · archive ${ph({ archiveDigest: pairing.archive_digest })}`}</p>
    {receipt ? null : pairing.abort_signed
      ? <button className="desk-button mt-3" type="button" disabled={stored.isPending} onClick={() => stored.mutate()}>
        {stored.isPending ? t`Getting the receipt…` : t`Show the abort receipt again`}</button>
      : <DangerZone title={title} consequence={t`The archive can then never go live on this server, and the old server can open the space again.`}
        action={{ label: title, pending: sign.isPending, pendingLabel: t`Signing the receipt…`,
          onClick: () => confirm({ title, name: pairing.migration_id.slice(0, 8), consequence: t`Take the receipt to the old server. To move the space later, export it again.`, onConfirm: () => sign.mutate() }) }} />}
    <ErrorText error={sign.error ?? stored.error} field="receipt" />
    <AbortReceiptOutput receipt={receipt} jobId={pairing.migration_id} />
    {confirmation}
  </article>;
}
