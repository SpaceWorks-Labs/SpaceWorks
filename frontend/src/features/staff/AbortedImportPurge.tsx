import { t } from "@lingui/core/macro";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { PurgeDialog } from "./platformSpaces/PurgeDialog";
import { getSpaceHealth } from "./platformSpaces/spacesApi";
import { tenantMigrationKeys } from "./tenantMigrationApi";
import { ErrorText } from "./tenantMigrationUi";

/** An aborted import never opens, so its copied space can be purged from the import itself (decision 2305). */
export function AbortedImportPurge({ spaceId }: { spaceId: number }) {
  const client = useQueryClient();
  const space = useMutation({ mutationFn: () => getSpaceHealth(spaceId) });
  const close = () => {
    space.reset();
    void client.invalidateQueries({ queryKey: tenantMigrationKeys.imports });
    void client.invalidateQueries({ queryKey: tenantMigrationKeys.pairings });
  };
  return <>
    <button className="desk-button-danger-outline mt-3" type="button" disabled={space.isPending} onClick={() => space.mutate()}>{t`Purge this space`}</button>
    <ErrorText error={space.error} />
    {space.data ? <PurgeDialog card={space.data} onClose={close} /> : null}
  </>;
}
