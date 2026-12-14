import { t } from "@lingui/core/macro";
import { useState } from "react";

import { Tabs } from "../../components/ui";
import { ProjectsGallery } from "./ProjectsGallery";
import { SkillsDirectory } from "./SkillsDirectory";

/** The member-area "Community" extras, shown only while `membership.showcase` is on for the space. */
export function ShowcaseTabs({ makerspaceId }: { makerspaceId: number }) {
  const [tab, setTab] = useState<"skills" | "projects">("skills");
  return <div className="grid gap-3 mt-4">
    <Tabs label={t`Community showcase`} activeKey={tab} onChange={key => setTab(key === "projects" ? "projects" : "skills")}
      tabs={[{ key: "skills", label: t`Skills directory` }, { key: "projects", label: t`Projects gallery` }]}>
      {tab === "skills" ? <SkillsDirectory makerspaceId={makerspaceId} /> : <ProjectsGallery makerspaceId={makerspaceId} />}
    </Tabs>
  </div>;
}
