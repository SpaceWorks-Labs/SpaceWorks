/**
 * An emptied number box is "no number yet" (NaN), never 0 (class 2105). The form's own whole-number
 * check refuses NaN, so an empty box blocks saving with a sentence instead of sending a zero.
 */
export const numberDraft = (text: string): number => text.trim() === "" ? Number.NaN : Number(text);
export const numberDraftText = (value: number): number | "" => Number.isNaN(value) ? "" : value;
