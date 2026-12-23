import { t } from "@lingui/core/macro";
import { createContext, useContext, useState } from "react";
import { AsyncSearchPicker, type PickerOption } from "../staff/AsyncSearchPicker";

export type MemberChoice = { profile_id: number; name: string; handle: string };
/** The people this page's owner may link. The editor that loaded them provides them once for every team entry. */
export const PageMemberChoices = createContext<MemberChoice[]>([]);

const SHOWN = 20;
const option = (row: MemberChoice): PickerOption => ({ id: row.profile_id, label: row.name, detail: `@${row.handle}` });

/** Choose a linked member by name (screens-07 F19); only people with a public profile are offered. */
export function TeamMemberPicker({ profileId, onChange }: { profileId: number; onChange: (profileId: number) => void }) {
  const choices = useContext(PageMemberChoices);
  const [term, setTerm] = useState("");
  const current = choices.find(row => row.profile_id === profileId);
  const words = term.toLocaleLowerCase();
  const options = choices.filter(row => `${row.name} @${row.handle}`.toLocaleLowerCase().includes(words)).slice(0, SHOWN).map(option);
  return <AsyncSearchPicker label={t`Member`} helper={t`Search by name. Only members with a public profile are listed.`}
    selected={!profileId ? [] : [current ? option(current) : { id: profileId, label: t`A linked member who is not in this list` }]}
    options={options} onSearch={setTerm} emptyText={t`No member with a public profile matches.`}
    onChange={next => onChange(next.at(-1)?.id ?? 0)} />;
}
