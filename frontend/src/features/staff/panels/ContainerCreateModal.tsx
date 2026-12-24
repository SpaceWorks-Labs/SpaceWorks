import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ErrorText, Field, Modal } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { placeFieldErrors } from "../../../lib/api/errors";
import { invalidateContainerViews, invalidateQrViews } from "../queryInvalidation";
import type { Container } from "./ContainersPanel";
import { BoxArt } from "../../../components/BoxSpinner";
import { useUnsavedWork } from "../../../lib/unsavedWork";

/** POST /admin/qr/boxes creates the box and its QR label in one step (apps/boxes CreateBoxQrView). */
export function ContainerCreateModal({ makerspaceId, open, onClose, onCreated }: { makerspaceId: number; open: boolean; onClose: () => void; onCreated: (container: Container) => void }) {
  const queryClient = useQueryClient();
  const [label, setLabel] = useState("");
  const [location, setLocation] = useState("");
  const [description, setDescription] = useState("");
  useUnsavedWork(open && [label, location, description].some(Boolean));
  const reset = () => { setLabel(""); setLocation(""); setDescription(""); create.reset(); };
  const create = useMutation({
    mutationFn: () => staffRequest<Container>("/admin/qr/boxes", { method: "POST",
      body: JSON.stringify({ makerspace_id: makerspaceId, label: label.trim(), location: location.trim(), description: description.trim() }) }),
    onSuccess: (created) => {
      invalidateContainerViews(queryClient, makerspaceId);
      invalidateQrViews(queryClient, makerspaceId);
      reset();
      onCreated(created);
    },
  });
  // UX-B: a 400 sits on the field it names; anything else stays in the alert.
  const placed = placeFieldErrors(create.error, ["label", "location", "description"]);
  const close = () => { if (!create.isPending) { reset(); onClose(); } };
  return <Modal open={open} onClose={close} title={t`New container`} footer={<div className="desk-actions flex flex-wrap justify-end gap-2">
    <button className="desk-button-ghost" type="button" disabled={create.isPending} onClick={close}>{t`Cancel`}</button>
    <button className="desk-button-primary" type="submit" form="container-create" disabled={create.isPending || !label.trim()}>{create.isPending ? <><BoxArt size={16} mono />{t`Creating…`}</> : t`Create container`}</button>
  </div>}>
    <form id="container-create" className="grid gap-4" onSubmit={event => { event.preventDefault(); if (label.trim()) create.mutate(); }}>
      <p className="text-sm text-muted">{t`A QR label is created with it. Print it from the container's page, or add it to a batch in QR labels.`}</p>
      <Field label={t`Label`} error={placed.on("label")}><input className="desk-input" value={label} onChange={event => setLabel(event.target.value)} /></Field>
      <Field label={t`Location (optional)`} error={placed.on("location")}><input className="desk-input" value={location} onChange={event => setLocation(event.target.value)} /></Field>
      <Field label={t`Description (optional)`} error={placed.on("description")}><textarea className="desk-input min-h-20" value={description} onChange={event => setDescription(event.target.value)} /></Field>
      <ErrorText message={placed.general || undefined} />
    </form>
  </Modal>;
}
