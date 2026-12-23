import { useQuery } from "@tanstack/react-query";
import { admissionKeys, admissionSettings } from "../../members/membershipAdmissionApi";
import type { VersionedCustomFormSchema } from "../../forms/customFormTypes";

export type SmartQuestion = { id: string; label: string; options: { value: string; label: string }[] };
/** A rule compares text, so only questions whose stored answer is text or a choice can be matched. */
const TEXT_ANSWERS = new Set(["short_text", "paragraph", "long_text", "email", "phone", "url", "date", "time", "single_choice", "multi_choice", "dropdown"]);

export function smartQuestions(schema: VersionedCustomFormSchema | undefined): SmartQuestion[] {
  const questions = Array.isArray(schema) ? schema : schema?.questions ?? [];
  return questions.filter(question => TEXT_ANSWERS.has(question.type)).map(question => ({ id: question.id, label: question.label,
    options: (question.options ?? []).map(option => typeof option === "string" ? { value: option, label: option } : { value: option.id, label: option.label }) }));
}

/** The space's application questions. Empty while the form is off, or when this person may not read the settings. */
export function useSmartQuestions(makerspaceId: number): SmartQuestion[] {
  const settings = useQuery({ queryKey: admissionKeys.settings(makerspaceId), queryFn: () => admissionSettings(makerspaceId), retry: false });
  return smartQuestions(settings.data?.application_schema as VersionedCustomFormSchema | undefined);
}
