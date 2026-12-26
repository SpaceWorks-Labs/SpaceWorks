import { t } from "@lingui/core/macro";
import { EmptyState } from "../../components/ui";

/** The server closes the list of charges once a membership has ended, so an empty list says nothing about money still
 *  owed (screens-08-r4 F1). */
export function FormerMemberCharges({ slug }: { slug: string }) {
  return <EmptyState message={t`Your membership here has ended, so charges from that time are not shown. You may still owe something: ask the space.`}
    action={{ label: t`Contact the space`, href: `${slug ? `/m/${encodeURIComponent(slug)}` : ""}/#contact` }} />;
}
