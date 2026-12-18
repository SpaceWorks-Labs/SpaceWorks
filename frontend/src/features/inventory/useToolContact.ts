import { useState } from "react";

import { useContactRequest } from "./useContactRequest";
import { useRequestDraft } from "./useRequestDraft";

/**
 * Account-less self-checkout for a makerspace without member accounts (owner decision #91).
 *
 * Everyone there names themselves with name, phone and an email confirmed by a one-time
 * code, exactly like a borrow request. Each photo upload returns a grant bound to that
 * email, which the checkout or return must send back; a code is single-use, so it is
 * cleared after every handover while the typed details stay.
 */
export function useToolContact(makerspaceSlug: string, enabled: boolean) {
  const draft = useRequestDraft();
  const contact = useContactRequest(makerspaceSlug, draft, enabled);
  const [grants, setGrants] = useState<Record<number, { email: string; grant: string }>>({});
  const [photoNeeded, setPhotoNeeded] = useState(false);
  const email = draft.contactEmail.trim().toLowerCase();
  const grantFor = (id: number | null) => id !== null && grants[id]?.email === email ? grants[id].grant : undefined;
  return {
    enabled,
    details: contact.details && { ...contact.details, onEmailChange: (value: string) => {
      if (value.trim().toLowerCase() !== email) {
        if (Object.keys(grants).length) setPhotoNeeded(true);
        setGrants({});
        draft.setEmailCode("");
      }
      contact.details?.onEmailChange(value);
    } },
    photoNeeded,
    usableEvidence: (id: number | null) => !enabled || grantFor(id) ? id : null,
    ready: contact.ready,
    /** `undefined` off the contact path; "" means "type your email before the photo". */
    uploadEmail: enabled ? email : undefined,
    /** The typed code, for the kit preview, which checks it without spending it (#104). */
    code: draft.emailCode,
    remember: (evidenceId: number | null, grant?: string) => {
      if (evidenceId !== null && grant) setGrants((current) => ({ ...current, [evidenceId]: { email, grant } }));
    },
    body: (evidenceId: number | null) =>
      enabled ? { ...contact.payload, evidence_grant: grantFor(evidenceId) ?? "" } : {},
    afterHandover: () => { draft.setEmailCode(""); setGrants({}); setPhotoNeeded(false); },
  };
}

export type ToolContact = ReturnType<typeof useToolContact>;
