import { ph, t } from "@lingui/core/macro";
import { ConfirmDialog } from "../../components/ui";
import { toast } from "../../components/ui/toastStore";
import { WebsiteEmbedOrigins } from "./WebsiteEmbedOrigins";
import { CommitSelect } from "./CommitSelect";
import { ClosedNoticeSettings } from "./ClosedNoticeSettings";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../lib/api";
import type { Makerspace } from "./panels/shared";

export function MakerspacePublicSiteSettings({ makerspace, loading }: { makerspace: Makerspace; loading: boolean }) {
  const client = useQueryClient();
  // Publishing and unpublishing change what everyone outside sees, so both are asked first.
  const [publishing, setPublishing] = useState<boolean>();
  const [embedOpen, setEmbedOpen] = useState(false);
  const update = useMutation({
    mutationFn: (patch: Pick<Makerspace, "public_site_enabled" | "public_landing_page">) =>
      staffRequest<Makerspace>(`/admin/makerspaces/${makerspace.id}`, { method: "PATCH", body: JSON.stringify(patch) }),
    onSuccess: (_space, patch) => {
      setPublishing(undefined);
      toast(patch.public_site_enabled === undefined ? t`Homepage shortcut saved.` : patch.public_site_enabled ? t`Public site published.` : t`Public site unpublished.`);
      for (const key of ["makerspace-settings", "makerspaces", "tenant-bootstrap", "runtime-tenant", "runtime-tenant-origin", "public-makerspaces", "member"])
        void client.invalidateQueries({ queryKey: [key] });
      void client.invalidateQueries({ queryKey: ["staff", "makerspaces"] });
    },
  });
  return <div className="mt-5 space-y-3">
    <label className="min-h-11 flex gap-3 text-sm font-semibold"><input type="checkbox"
      checked={makerspace.public_site_enabled ?? true} disabled={loading || update.isPending}
      onChange={(event) => { update.reset(); setPublishing(event.target.checked); }} />{t`Publish public site`}</label>
    <p className="text-xs text-muted">{t`Controls directory visibility, browser embed keys and public machine pages. The inventory catalogue has its own switch.`}</p>
    <label className="grid gap-2 text-sm font-semibold">{t`Primary homepage shortcut`}<CommitSelect className="desk-input max-w-full" value={makerspace.public_landing_page ?? "auto"} disabled={loading || update.isPending}
        onCommit={(page) => update.mutate({ public_landing_page: page as Makerspace["public_landing_page"] })}>
        {[["auto", t`Automatic`], ["inventory", t`Inventory`], ["events", t`Events`], ["bookings", t`Bookings`], ["machines", t`Machines`], ["membership", t`Membership`]].map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </CommitSelect>
    </label>
    <p className="text-xs text-muted">{t`The homepage is an overview of your space. This choice puts an available area first in its shortcuts. Inventory has its own page; a disabled area is never offered.`}</p>
    {makerspace.enabled_features?.includes("public_site.closed_notice") ? <ClosedNoticeSettings makerspaceId={makerspace.id} /> : null}
    <details onToggle={(event) => setEmbedOpen(event.currentTarget.open)}><summary className="cursor-pointer font-semibold">{t`Website embedding`}</summary>{embedOpen ? <WebsiteEmbedOrigins makerspaceId={makerspace.id} /> : null}</details>
    <ConfirmDialog open={publishing !== undefined} title={publishing ? t`Publish your public site?` : t`Unpublish your public site?`}
      message={publishing ? t`Anyone can find ${ph({ spaceName: makerspace.name })} in the directory and open its public pages.`
        : t`${ph({ spaceName: makerspace.name })} leaves the directory, and website embeds and public machine pages stop working for visitors. Nothing is deleted, and you can publish again.`}
      confirmLabel={publishing ? t`Publish` : t`Unpublish`} tone={publishing ? "default" : "danger"} pending={update.isPending} error={update.error}
      onCancel={() => { update.reset(); setPublishing(undefined); }} onConfirm={() => update.mutate({ public_site_enabled: publishing })} />
    {update.error && publishing === undefined ? <p role="alert" className="text-sm text-danger">{update.error.message}</p> : null}
  </div>;
}
