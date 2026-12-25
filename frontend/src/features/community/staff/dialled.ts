const DIGIT = /\p{Nd}/u;

/** The value of one digit of any script. Digits come in unbroken runs of ten from zero to nine, so the place in the run says it. */
function digitValue(char: string) {
  let start = char.codePointAt(0) ?? 0;
  const code = start;
  while (start > 0 && DIGIT.test(String.fromCodePoint(start - 1))) start -= 1;
  return String((code - start) % 10);
}

/** The digits of a number: "+1 555-0100" and "001 5550100" are one phone, in whatever digits it was typed.
 *  The server reads them the same way (`makerspaces/guardian_change.py` `_dialled`); one list of spellings tests both. */
export const dialled = (phone: string) => phone.replace(/\P{Nd}/gu, "").replace(/\p{Nd}/gu, digitValue).replace(/^00/, "");
