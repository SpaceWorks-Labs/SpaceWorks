import { t } from "@lingui/core/macro";
import { useState } from "react";

import { Card } from "../../components/ui";
import { AsyncSearchPicker, type PickerOption } from "./AsyncSearchPicker";
import { useAssignSpeaker, useInviteSpeaker, useSpeakerCandidates } from "./eventSpeakersApi";
import { panelField, panelInput, panelReveal } from "./eventPanelStyles";
import { eventErrorText } from "./eventUi";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../lib/unsavedWork";

export type SpeakerSection = { slug: string; title: string };
const RELATION = () => ({ member: t`Member`, staff: t`Staff`, registrant: t`Registered for this event` }) as const;

/** Links an optional website speaker profile; offered only when the event website has one. */
function SectionSelect({ sections, value, onChange, disabled }: { sections: SpeakerSection[]; value: string; onChange: (slug: string) => void; disabled: boolean }) {
  if (!sections.length) return null;
  return <label className={panelField}>{t`Website speaker profile (optional)`}<select className={panelInput} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
      <option value="">{t`Not linked`}</option>{sections.map((row) => <option key={row.slug} value={row.slug}>{row.title || row.slug}</option>)}
    </select></label>;
}

function CheckInToggle({ checked, onChange, disabled, unitLimited }: { checked: boolean; onChange: (value: boolean) => void; disabled: boolean; unitLimited: boolean }) {
  // Door access covers the whole event, so a role limited to one unit cannot give it (decision 2301).
  if (unitLimited) return <p role="note" className="text-sm text-muted">{t({ id: "events.speakers.checkInUnitLimited", message: "Your role is limited to one unit, so you can't give this speaker check-in access." })}</p>;
  return <label className="flex min-h-11 items-center gap-2 text-sm text-ink"><input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />{t`Also allow check-in`}</label>;
}

/** Assign an existing account: a member, staff member or registrant found by search. */
export function AssignSpeakerForm({ eventId, sections, disabled, unitLimited = false }: { eventId: number; sections: SpeakerSection[]; disabled: boolean; unitLimited?: boolean }) {
  const [term, setTerm] = useState("");
  const [picked, setPicked] = useState<PickerOption | null>(null);
  const [section, setSection] = useState("");
  const [wantsCheckIn, setCheckIn] = useState(true);
  const checkIn = wantsCheckIn && !unitLimited;
  const candidates = useSpeakerCandidates(eventId, term);
  const assign = useAssignSpeaker(eventId);
  const options = (term.length >= 2 ? candidates.data?.results ?? [] : []).map((row) => ({ id: row.id, label: row.display_name || row.username, detail: `${row.username} · ${RELATION()[row.relation] ?? row.relation}` }));
  return <Card><form className="grid gap-4" aria-label={t`Assign a speaker`} onSubmit={(e) => {
    e.preventDefault();
    if (!picked) return;
    assign.mutate({ user_id: picked.id, grant_check_in: checkIn, ...(section ? { section_slug: section } : {}) }, { onSuccess: () => { setPicked(null); setSection(""); } });
  }}>
    <h4 className="title-section">{t`Assign an account`}</h4>
    <AsyncSearchPicker label={t`Speaker account`} helper={t`Search members, staff and people registered for this event. Type at least two characters.`}
      placeholder={t`Search by name or username`} selected={picked ? [picked] : []} options={options}
      loading={term.length >= 2 && candidates.isFetching} error={candidates.error ? eventErrorText(candidates.error) : null}
      emptyText={term.length >= 2 ? t`No matching accounts.` : t`Type at least two characters.`}
      onSearch={setTerm} onChange={(next) => setPicked(next[next.length - 1] ?? null)} disabled={disabled} />
    <SectionSelect sections={sections} value={section} onChange={setSection} disabled={disabled} />
    <CheckInToggle checked={checkIn} onChange={setCheckIn} disabled={disabled} unitLimited={unitLimited} />
    {assign.error ? <p role="alert" className="text-sm text-danger">{eventErrorText(assign.error)}</p> : null}
    <button className="desk-button-primary justify-self-start" type="submit" disabled={disabled || !picked || assign.isPending}>{assign.isPending ? <><BoxArt size={16} mono />{t`Assigning…`}</> : t`Assign speaker`}</button>
  </form></Card>;
}

/** For a speaker without an account here yet: a one-time link they claim after signing in. */
export function InviteSpeakerForm({ eventId, sections, disabled, unitLimited = false }: { eventId: number; sections: SpeakerSection[]; disabled: boolean; unitLimited?: boolean }) {
  const [name, setName] = useState("");
  useUnsavedWork(name !== "");
  const [section, setSection] = useState("");
  const [wantsCheckIn, setCheckIn] = useState(true);
  const checkIn = wantsCheckIn && !unitLimited;
  const [claimUrl, setClaimUrl] = useState("");
  const [copied, setCopied] = useState("");
  const invite = useInviteSpeaker(eventId);
  return <Card><form className="grid gap-4" aria-label={t`Create a speaker claim link`} onSubmit={(e) => {
    e.preventDefault();
    invite.mutate({ display_name: name.trim(), grant_check_in: checkIn, ...(section ? { section_slug: section } : {}) }, {
      onSuccess: (data) => { setClaimUrl(data.claim_url); setCopied(""); setName(""); setSection(""); },
    });
  }}>
    <h4 className="title-section">{t`Create claim link`}</h4>
    <p className="text-sm text-muted">{t`The speaker opens the link, signs in or creates an account, and is linked to this event.`}</p>
    <label className={panelField}>{t`Speaker name`}<input className={panelInput} required maxLength={200} value={name} disabled={disabled} onChange={(e) => setName(e.target.value)} /></label>
    <SectionSelect sections={sections} value={section} onChange={setSection} disabled={disabled} />
    <CheckInToggle checked={checkIn} onChange={setCheckIn} disabled={disabled} unitLimited={unitLimited} />
    {invite.error ? <p role="alert" className="text-sm text-danger">{eventErrorText(invite.error)}</p> : null}
    <button className="desk-button-primary justify-self-start" type="submit" disabled={disabled || !name.trim() || invite.isPending}>{invite.isPending ? <><BoxArt size={16} mono />{t`Creating…`}</> : t`Create claim link`}</button>
  </form>
    {claimUrl ? <LiveStatus as="div" className={`${panelReveal} mt-4`}>
      <p>{t`Copy this link now. It is shown once and works for one account.`}</p>
      <output className="break-all code-text">{claimUrl}</output>
      <div className="flex flex-wrap gap-2">
        <button className="desk-button" type="button" onClick={async () => {
          try { await navigator.clipboard.writeText(claimUrl); setCopied(t`Link copied.`); }
          catch { setCopied(t`Copy failed. Select the link and copy it.`); }
        }}>{t`Copy link`}</button>
        <button className="desk-button" type="button" onClick={() => setClaimUrl("")}>{t`Hide link`}</button>
      </div>
      {copied ? <p className="text-sm">{copied}</p> : null}
    </LiveStatus> : null}
  </Card>;
}
