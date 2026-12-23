import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { SettingsSection } from "../../../components/ui";
import { MyProjects } from "../../showcase/MyProjects";
import { myProjectsKey } from "../../showcase/api";
import { fieldError } from "./profileEditApi";
import { useImportableSubmissions, useImportSubmission } from "./achievementsApi";
import { SectionToggle } from "./SectionToggle";
import { LogoLoader } from "../../../components/LogoLoader";
import { LiveStatus } from "../../../components/ui/LiveStatus";

/** "Import from my hackathon submissions": only the caller's own, never already-imported ones. Title, summary and https links are copied. */
function ImportFromSubmissions() {
  const [open, setOpen] = useState(false);
  const list = useImportableSubmissions(open);
  const imported = useImportSubmission();
  const client = useQueryClient();
  const rows = list.data ?? [];
  return <div className="grid gap-3">
    <button type="button" className="desk-button w-fit" aria-expanded={open} onClick={() => { imported.reset(); setOpen(value => !value); }}>{t`Import from my hackathon submissions`}</button>
    {open ? <div className="grid gap-2 rounded-control border border-line p-3">
      {list.isLoading ? <LogoLoader size={48} className="min-h-12 py-3" /> : null}
      {list.error ? <p role="alert" className="text-sm text-danger">{t`Couldn't load your submissions. Try again.`}</p> : null}
      {!list.isLoading && !list.error && !rows.length ? <p className="text-sm text-muted">{t`No submissions to import yet.`}</p> : null}
      <ul className="grid gap-2">{rows.map(row => <li key={row.id} className="flex flex-wrap items-center justify-between gap-3">
        <span className="grid min-w-0"><span className="break-words font-semibold text-ink">{row.title}</span>
          <span className="text-sm text-muted">{[row.event_title, row.space_name].filter(Boolean).join(" · ")}</span></span>
        {row.already_imported ? <span className="chip">{t`Imported`}</span>
          : <button type="button" className="desk-button" disabled={imported.isPending} onClick={() => imported.mutate(row.id, { onSuccess: () => { void client.invalidateQueries({ queryKey: myProjectsKey }); } })}>{t`Import ${ph({ title: row.title })}`}</button>}
      </li>)}</ul>
      {imported.error ? <p role="alert" className="text-sm text-danger">{fieldError(imported.error, "projects")}</p> : null}
      {imported.isSuccess ? <LiveStatus className="text-sm text-success-ink">{t`Imported "${ph({ title: imported.data.title })}". Find it in your projects.`}</LiveStatus> : null}
    </div> : null}
  </div>;
}

/** The project list lives on its own API (member/projects), not in the profile form: each project saves itself. */
export function ProjectsFields({ selfId }: { selfId: number | null }) {
  return <SettingsSection title={t`Projects`} description={t`Things you have built. Add teammates and they show it on their profile too. Imported ones come from your own hackathon submissions.`}>
    <div className="grid gap-3 py-4">
      <MyProjects selfId={selfId} />
      <ImportFromSubmissions />
      <SectionToggle section="projects" label={t`Show my projects`} />
    </div>
  </SettingsSection>;
}
