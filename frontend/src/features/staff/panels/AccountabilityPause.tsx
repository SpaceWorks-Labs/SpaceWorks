import { t } from "@lingui/core/macro";
import { useState } from "react";

import { Modal } from "../../../components/ui";
import { StaffMemberPause } from "../../community/pause/StaffMemberPause";
import type { Makerspace } from "./shared";

/** Decision 2124: whoever manages members stops one person in this space only, with the pause the member terms already offer. */
export function AccountabilityPause({ makerspace, membershipId, name }: { makerspace: Makerspace; membershipId: number; name: string }) {
  const [open, setOpen] = useState(false);
  const features = makerspace.enabled_features ?? [];
  if (!features.includes("membership.freeze")) return null;
  return <>
    <button type="button" className="desk-button" aria-label={t`Pause the membership of ${name}`} onClick={() => setOpen(true)}>{t`Pause this membership…`}</button>
    <Modal open={open} onClose={() => setOpen(false)} title={t`Pause the membership of ${name}`}>
      <p className="text-sm text-muted">{t`While it is paused, this person can't borrow, book, use machines or check in at this space. They can still return things. Other spaces are not affected.`}</p>
      <StaffMemberPause makerspaceId={makerspace.id} membershipId={membershipId} features={features} />
    </Modal>
  </>;
}
