import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { LogoLoader } from "../../components/LogoLoader";
import { QueryErrors } from "../../components/ui/QueryErrors";
import { guestErrorText } from "../guestPasses/api";
import { FormBuilderV2 } from "./FormBuilderV2";
import { FormV2Fields } from "./FormV2Fields";
import { newQuizSchema, quizKeys, quizStaffApi } from "./quizApi";
import { QuizSettingsEditor } from "./QuizSettingsEditor";
import { QuizVersions } from "./QuizVersions";
import type { FormSchemaV2, FormState } from "./types";

const EMPTY: FormState = { answers: {}, derivations: {}, save_choices: {}, saved_detail_versions: {} };

/**
 * The test builder (JOIN-B): title, questions of every type with points and an answer key, blocks, conditions,
 * pass mark and attempts, a member preview (the answer-key-free view the server would send) and version history.
 * Saving writes a new immutable revision when the schema changed; attempts are always graded on the revision taken.
 */
export function QuizBuilder({ makerspaceId, quizId, onClose }: { makerspaceId: number; quizId: number | null; onClose: (savedId?: number) => void }) {
  const client = useQueryClient();
  const existing = useQuery({ queryKey: quizKeys.one(makerspaceId, quizId ?? 0), enabled: quizId !== null, queryFn: () => quizStaffApi.get(makerspaceId, quizId as number) });
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [schema, setSchema] = useState<FormSchemaV2>(newQuizSchema());
  const [preview, setPreview] = useState<FormSchemaV2 | null>(null);
  const [answers, setAnswers] = useState<FormState>(EMPTY);
  const previewHeading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { if (preview) previewHeading.current?.focus(); }, [preview]);
  useEffect(() => {
    if (existing.data) { setTitle(existing.data.title); setDescription(existing.data.description); setSchema(existing.data.schema); }
  }, [existing.data]);
  const save = useMutation({
    mutationFn: () => quizId === null ? quizStaffApi.create(makerspaceId, { title, description, schema }) : quizStaffApi.update(makerspaceId, quizId, { title, description, schema }),
    onSuccess: async (saved) => { await client.invalidateQueries({ queryKey: quizKeys.all(makerspaceId) }); onClose(saved.id); },
  });
  const show = useMutation({
    mutationFn: () => quizStaffApi.preview(makerspaceId, schema),
    onSuccess: (data) => { setPreview(data.member_schema); setAnswers(EMPTY); },
  });
  if (quizId !== null && existing.isLoading) return <LogoLoader label={t`Loading test…`} size={48} className="min-h-16 py-3" />;
  if (quizId !== null && !existing.data) return <div className="grid gap-3">
    <QueryErrors queries={[existing]} />
    <button className="desk-button min-h-11 justify-self-start" type="button" onClick={() => onClose()}>{t`Close`}</button>
  </div>;
  const totalPoints = schema.questions.reduce((sum, q) => sum + (q.quiz?.points ?? 0), 0);
  return <div className="grid gap-4"><form className="grid gap-4" aria-label={t`Test builder`} onSubmit={e => { e.preventDefault(); save.mutate(); }}>
    <QueryErrors queries={[existing]} />
    <label className="grid gap-1 text-sm">{t`Test title`}<input className="desk-input" required maxLength={200} value={title} onChange={e => setTitle(e.target.value)} /></label>
    <label className="grid gap-1 text-sm">{t`Description (optional)`}<textarea className="desk-input min-h-16" maxLength={2000} value={description} onChange={e => setDescription(e.target.value)} /></label>
    {schema.quiz ? <QuizSettingsEditor value={schema.quiz} onChange={quiz => setSchema({ ...schema, quiz })} /> : null}
    <p className="text-sm text-muted" role="status">{t`Total points: ${totalPoints}. Passing a test is only a recorded result; it grants nothing else.`}</p>
    <FormBuilderV2 quiz value={schema} onChange={setSchema} />
    <div className="flex flex-wrap items-center gap-3">
      <button className="desk-button-primary min-h-11" type="submit" disabled={save.isPending || !title.trim() || !schema.questions.length}>{quizId === null ? t`Create test` : t`Save changes`}</button>
      <button className="desk-button min-h-11" type="button" disabled={show.isPending || !schema.questions.length} onClick={() => show.mutate()}>{t`Preview as a member`}</button>
      <button className="desk-button min-h-11" type="button" onClick={() => onClose()}>{t`Close`}</button>
    </div>
    {save.error ? <p role="alert" className="text-sm text-danger">{guestErrorText(save.error)}</p> : null}
    {show.error ? <p role="alert" className="text-sm text-danger">{guestErrorText(show.error)}</p> : null}
  </form>
    {preview ? <section aria-label={t`Member preview`} className="grid gap-3 rounded-2xl border border-line p-4">
      <h3 ref={previewHeading} tabIndex={-1} className="title-section">{t`What a member sees`}</h3>
      <FormV2Fields schema={preview} value={answers} onChange={setAnswers} allowSavedDetails={false} showDisclosure={false} />
    </section> : null}
    {quizId !== null ? <QuizVersions makerspaceId={makerspaceId} quizId={quizId} /> : null}
  </div>;
}
