import { t } from "@lingui/core/macro";
import { useState } from "react";

import { ProjectsGallery } from "./ProjectsGallery";
import { SkillsDirectory } from "./SkillsDirectory";

/** The member-area "Community" extras, shown only while `membership.showcase` is on for the space. */
export function ShowcaseTabs({ makerspaceId }: { makerspaceId: number }) {
  const [tab, setTab] = useState<"skills" | "projects">("skills");
  const button = (key: typeof tab, label: string) => <button type="button" role="tab" aria-selected={tab === key}
    className={tab === key ? "desk-button-primary" : "desk-button"} onClick={() => setTab(key)}>{label}</button>;
  return <div className="grid gap-3 mt-4">
    <div role="tablist" aria-label={t`Community showcase`} className="flex flex-wrap gap-2">{button("skills", t`Skills directory`)}{button("projects", t`Projects gallery`)}</div>
    {tab === "skills" ? <SkillsDirectory makerspaceId={makerspaceId} /> : <ProjectsGallery makerspaceId={makerspaceId} />}
  </div>;
}
