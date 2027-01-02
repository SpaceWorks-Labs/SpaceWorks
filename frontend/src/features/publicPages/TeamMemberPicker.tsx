import { t } from "@lingui/core/macro";
import { createContext, useContext, useEffect, useRef, useState } from "react";
import { AsyncSearchPicker, type PickerOption } from "../staff/AsyncSearchPicker";

export type MemberChoice = { profile_id: number; name: string; handle: string };
/** The people this page's owner may link. The editor that loaded them provides them once for every team entry. */
export const PageMemberChoices = createContext<MemberChoice[]>([]);
/** More people qualify than the server lists (screens-07 r2 F8). */
export const PageMemberChoicesCut = createContext(false);

const SHOWN = 20;
const option = (row: MemberChoice): PickerOption => ({ id: row.profile_id, label: row.name, detail: `@${row.handle}` });

/** Choose a linked member by name (screens-07 F19); only people with a public profile are offered. */
export function TeamMemberPicker({ profileId, onChange }: { profileId: number; onChange: (profileId: number) => void }) {
  const choices = useContext(PageMemberChoices);
  const cut = useContext(PageMemberChoicesCut);
  const [term, setTerm] = useState("");
  // An entry without a member stops the form like any other required field: the browser puts the editor on this search box.
  const box = useRef<HTMLDivElement>(null);
  const [refused, setRefused] = useState(false);
  const missing = t`Choose a member, or remove this person.`;
  useEffect(() => { box.current?.querySelector("input")?.setCustomValidity(profileId ? "" : missing); }, [profileId, missing]);
  const current = choices.find(row => row.profile_id === profileId);
  const words = term.toLocaleLowerCase();
  const options = choices.filter(row => `${row.name} @${row.handle}`.toLocaleLowerCase().includes(words)).slice(0, SHOWN).map(option);
  return <div ref={box} onInvalidCapture={() => setRefused(true)}><AsyncSearchPicker label={t`Member`} error={refused && !profileId ? missing : null}
    helper={cut ? t`Search by name. Only members with a public profile are listed, and only the first 500 people.` : t`Search by name. Only members with a public profile are listed.`}
    selected={!profileId ? [] : [current ? option(current) : { id: profileId, label: t`A linked member who is not in this list` }]}
    options={options} onSearch={setTerm} emptyText={cut ? t`Nobody among the first 500 people matches.` : t`No member with a public profile matches.`}
    onChange={next => onChange(next.at(-1)?.id ?? 0)} /></div>;
}
