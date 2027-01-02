import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { ArrowDown, ArrowUp, Copy, Heading, Image as ImageIcon, Plus, Text, Trash2 } from "lucide-react";
import { Card } from "../../components/ui";
import { QuestionEditor } from "./QuestionEditor";
import { SectionHeadingEditor } from "./SectionHeadingEditor";
import { MAX_SECTIONS, newSection, nextSectionAnchor, withoutQuestion } from "./sections";
import { questionTypeLabel } from "./questionLabels";
import { FILE_PURPOSES, TRAVEL_MODES, QUESTION_TYPES, type FormContext, type FormSchemaV2, type FormSection, type Question, type QuestionType } from "./types";
import { QUIZ_TYPES } from "./QuizQuestionEditor";

/** Starting configuration of a new question of each type that needs some (the server refuses a scale or grid with none). */
function starter(type: QuestionType): Partial<Question> {
  const axis = (label: string) => ({ id: `g-${crypto.randomUUID().slice(0, 8)}`, label });
  switch (type) {
    case "linear_scale": return { scale: { min: 1, max: 5 } };
    case "rating": return { scale: { max: 5 } };
    case "grid_single": case "grid_multi": return { grid: { rows: [axis(t`Row 1`)], columns: [axis(t`Column 1`), axis(t`Column 2`)] } };
    case "signature": return { consent: { statement: t`I agree to the terms above.` } };
    case "single_choice": case "multi_choice": case "dropdown": return { options: [{ id: "first", label: t`First choice` }] };
    default: return {};
  }
}

/** `memberCard`: a membership join form, whose plain answers may print on the member card (parity O-B4).
 * `badge`: an event's registration form, whose plain answers may print on attendee badges. */
export function FormBuilderV2({ value, onChange, errors = {}, context, currency, memberCard = false, badge = false, quiz = false }: { value: FormSchemaV2; onChange: (value: FormSchemaV2) => void; errors?: Record<string, string>; context?: FormContext; currency?: string; memberCard?: boolean; badge?: boolean; quiz?: boolean }) {
  const [type, setType] = useState<QuestionType>("short_text");
  const [announcement, setAnnouncement] = useState("");
  const available = QUESTION_TYPES.filter(item => (!quiz || (QUIZ_TYPES as readonly string[]).includes(item)) && (context !== "stage" || !["date_of_birth", "age_at_event"].includes(item)) && (item !== "file" || context));
  const selectedType = available.includes(type) ? type : "short_text";
  const sections = value.sections ?? [];
  const setSections = (next: FormSection[]) => onChange({ ...value, sections: next });
  const anchor = nextSectionAnchor(value);
  const move = (index: number, direction: number) => {
    const questions = [...value.questions];
    [questions[index], questions[index + direction]] = [questions[index + direction], questions[index]];
    const position = index + direction + 1;
    onChange({ ...value, questions }); setAnnouncement(t`Moved question to position ${position}. Validate conditions before saving.`);
  };
  const duplicate = (index: number) => {
    const source = value.questions[index];
    const copy: Question = { ...structuredClone(source), id: `q-${crypto.randomUUID()}`, label: t`${ph({ label: source.label })} (copy)`.slice(0, 200), show_if: undefined, profile_field_key: undefined, printable: undefined };
    const questions = [...value.questions]; questions.splice(index + 1, 0, copy);
    onChange({ ...value, questions }); setAnnouncement(t`Question duplicated.`);
  };
  const addBlock = (kind: FormSection["kind"], text: string) => {
    if (!anchor) return;
    setSections([...sections, newSection(anchor, text, kind)]); setAnnouncement(t`Block added. Choose the question it sits above.`);
  };
  return <section className="grid gap-4" aria-label={t`Form builder`}><p role="status" className="sr-only">{announcement}</p>
    <p className="text-sm text-muted">{t`Conditions can refer only to earlier questions. Saving a new revision preserves answers already locked to an earlier revision.`}</p>
    {value.questions.map((question, index) => <div key={question.id} className="grid gap-3">
      {sections.filter(section => section.before === question.id).map(section => <SectionHeadingEditor key={section.id} section={section} questions={value.questions}
        onChange={next => setSections(sections.map(item => item.id === next.id ? next : item))}
        onRemove={() => { setSections(sections.filter(item => item.id !== section.id)); setAnnouncement(t`Heading removed.`); }} />)}
      <Card>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2"><h3 className="title-section">{t`Question ${ph({ number: index + 1 })} · ${ph({ questionTypeLabel: questionTypeLabel(question.type) })}`}</h3><div className="flex gap-2">
        <button className="desk-button" type="button" aria-label={t`Move ${ph({ questionLabel: question.label })} up`} disabled={index === 0} onClick={() => move(index, -1)}><ArrowUp size={20} aria-hidden="true" /></button>
        <button className="desk-button" type="button" aria-label={t`Move ${ph({ questionLabel: question.label })} down`} disabled={index === value.questions.length - 1} onClick={() => move(index, 1)}><ArrowDown size={20} aria-hidden="true" /></button>
        <button className="desk-button" type="button" aria-label={t`Duplicate ${ph({ questionLabel: question.label })}`} disabled={value.questions.length >= 50} onClick={() => duplicate(index)}><Copy size={20} aria-hidden="true" /></button>
        <button className="desk-button-danger-outline" type="button" aria-label={t`Delete ${ph({ questionLabel: question.label })}`} onClick={event => {
          event.currentTarget.closest("section")?.querySelector<HTMLSelectElement>("[data-new-question-type]")?.focus();
          onChange(withoutQuestion(value, question.id));
          setAnnouncement(t`Question removed.`);
        }}><Trash2 size={20} aria-hidden="true" /></button>
      </div></div>
      <QuestionEditor context={context} memberCard={memberCard} badge={badge} quiz={quiz} question={question} earlier={value.questions.slice(0, index)} onChange={q => onChange({ ...value, questions: value.questions.map(item => item.id === q.id ? q : item) })} />
      {errors[question.id] ? <p role="alert" className="mt-2 text-sm text-danger">{errors[question.id]}</p> : null}
    </Card></div>)}
    <div className="flex flex-wrap items-end gap-3"><label className="grid gap-1 text-sm">{t`Question type`}<select className="desk-input" data-new-question-type value={selectedType} onChange={e => setType(e.target.value as QuestionType)}>{available.map(item => <option key={item} value={item}>{questionTypeLabel(item)}</option>)}</select></label>
      <button className="desk-button" type="button" disabled={value.questions.length >= 50} onClick={() => {
        const financeFile = selectedType === "file" && context !== "stage";
        onChange({ ...value, questions: [...value.questions, { id: `q-${crypto.randomUUID()}`, type: selectedType, label: t`New question`, required: false,
          sensitive: financeFile, disclosure: { organizer: !financeFile, reviewer: false, judge: false },
          ...starter(selectedType),
          ...(quiz ? { quiz: { points: 0 } } : {}),
          ...(selectedType === "money" ? { money: { currencies: currency ? [currency.toUpperCase()] : [], min_minor: 0, max_minor: 10000000 } } : {}),
          ...(selectedType === "file" && context ? { file: { purpose: FILE_PURPOSES[context], max_files: 1, max_bytes_each: 10485760 } } : {}),
          ...(selectedType === "itinerary" ? { itinerary: { modes: [...TRAVEL_MODES] } } : {}) }] });
      }}><Plus size={20} aria-hidden="true" />{t`Add question`}</button>
      <button className="desk-button" type="button" disabled={!anchor || sections.length >= MAX_SECTIONS} onClick={() => {
        if (!anchor) return;
        setSections([...sections, newSection(anchor, t`New section`)]); setAnnouncement(t`Heading added. Choose the question it sits above.`);
      }}><Heading size={20} aria-hidden="true" />{t`Add section heading`}</button>
      <button className="desk-button" type="button" disabled={!anchor || sections.length >= MAX_SECTIONS} onClick={() => addBlock("description", t`Write your description here.`)}><Text size={20} aria-hidden="true" />{t`Add description`}</button>
      <button className="desk-button" type="button" disabled={!anchor || sections.length >= MAX_SECTIONS} onClick={() => addBlock("image", t`Describe the image`)}><ImageIcon size={20} aria-hidden="true" />{t`Add image`}</button></div>
    {!anchor ? <p className="text-sm text-muted">{t`Add a question first; a section heading sits above a question.`}</p> : null}
  </section>;
}
