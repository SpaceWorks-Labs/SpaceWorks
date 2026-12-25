import { ph, t } from "@lingui/core/macro";
import { useMutation } from "@tanstack/react-query";

import { DangerZone } from "../../components/ui";
import { useMigrationConfirmation } from "./MigrationConfirmation";
import { forceReopenSource } from "./sourceReopenApi";
import { ErrorText } from "./tenantMigrationUi";

/** Said before a forced reopening and afterwards: the old receipt may already be on the other server. */
export const ifServerComesBack = () => t`If the lost server comes back, keep it closed to everyone but you. If the copy is not active yet, choose Stop the import for good there. If it is already active, archive it there; no receipt is needed.`;

/** For a new server that is gone for good, so it can never give an abort receipt (decision 2269). */
export function ForceReopenSource({ makerspaceId, pairingId, spaceName, onReopened }: {
  makerspaceId: number; pairingId: string; spaceName: string; onReopened: () => void;
}) {
  const [confirm, confirmation] = useMigrationConfirmation();
  const reopen = useMutation({ mutationFn: () => forceReopenSource(makerspaceId, pairingId, spaceName), onSuccess: onReopened });
  const title = t`Reopen ${ph({ spaceName })} without a receipt`;
  return <>
    <DangerZone title={title} consequence={t`Only when the new server is gone for good and can never give its abort receipt.`}
      action={{ label: title, pending: reopen.isPending, pendingLabel: t`Reopening…`,
        onClick: () => confirm({ title, name: spaceName, onConfirm: () => reopen.mutate(),
          consequence: t`Nothing can prove that the copy on the new server is off. If it still runs, ${ph({ spaceName })} is open in two places, and loans, payments and members will differ between them. Changes made on the new server do not come back. The switch-over receipt is withdrawn.` + " " + ifServerComesBack() }) }} />
    <ErrorText error={reopen.error} />
    {confirmation}
  </>;
}
