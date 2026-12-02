import { CustomFormFields } from "../forms/CustomFormFields";
import type { CustomAnswers, VersionedCustomFormSchema } from "../forms/customFormTypes";
import type { Answers, FieldErrors, FileReference } from "../forms/types";
import { openFileLink, ownApplicationFileLink, useApplicationFileUploads, type ApplicationFileMode, type ApplicationFileScope } from "./applicationFiles";

/**
 * The applicant's side of a membership form (decision 989). A v2 form renders its file questions with an uploader
 * wired to the application upload store and an "open" link for the person's own files; a plain list form renders as
 * before. Without a space id there is nothing to upload to, so a file question says so instead of failing late.
 */
export function ApplicationFormFields({ makerspaceId, mode = "applicant", scope, schema, answers, onChange, errors, disabled }: {
  makerspaceId?: number;
  /** `desk`: staff filling in a walk-in's form (their uploads are staged under them, and cannot be reopened here). */
  mode?: ApplicationFileMode;
  scope: ApplicationFileScope;
  schema: VersionedCustomFormSchema;
  answers: CustomAnswers;
  onChange: (answers: CustomAnswers) => void;
  errors?: Record<string, string>;
  disabled?: boolean;
}) {
  const { upload } = useApplicationFileUploads(makerspaceId, scope, mode);
  if (schema && !Array.isArray(schema)) {
    const openFile = makerspaceId === undefined || mode === "desk" ? undefined : async (reference: FileReference) => openFileLink(await ownApplicationFileLink(makerspaceId, reference.asset_id));
    return <CustomFormFields schema={schema} answers={answers as Answers} onChange={(next) => onChange(next as CustomAnswers)}
      errors={errors as FieldErrors | undefined} disabled={disabled} context="application" uploadFiles={upload} openFile={openFile} />;
  }
  return <CustomFormFields schema={schema} answers={answers} onChange={onChange} errors={errors} disabled={disabled} />;
}
