import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { expect, it } from "vitest";

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) walk(path, out);
    else if (/\.tsx$/.test(name) && !/\.test\.tsx$/.test(name) && !/\.stories\./.test(name)) out.push(path);
  }
  return out;
}

// `valueAsNumber` is NaN for an empty box, and a fallback of 1 or more is not 0, so neither is flagged.
const READS_NUMBER = /Number\(\w+\.(?:target|currentTarget)\.value\)/;
const HANDLES_BLANK = /===\s*(?:""|'')|\.value\s*\?|\.value\.trim\(\)|\|\|\s*[1-9]/;
const BLANK_IS_ZERO = /\|\|\s*0\b/;

/** Every raw number box whose change handler would turn an emptied box into 0 (decision 2273, line-web-04b r2 F2). */
export function blankIsZeroBoxes(source: string): number[] {
  const lines: number[] = [];
  for (const match of source.matchAll(/type="number"/g)) {
    const start = source.lastIndexOf("<input", match.index);
    const end = source.indexOf("/>", match.index);
    if (start < 0 || end < 0) continue;
    const handler = (source.slice(start, end).split("onChange=")[1] ?? "").split(/\s on[A-Z]\w*=/)[0];
    if ((READS_NUMBER.test(handler) && !HANDLES_BLANK.test(handler)) || BLANK_IS_ZERO.test(handler))
      lines.push(source.slice(0, match.index).split("\n").length);
  }
  return lines;
}

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Every raw number box that keeps its text and converts it only on saving (`Number()`, `parseInt`, `parseFloat`,
 * `|| 0`) with no empty check anywhere in the file, so an emptied box would be saved as 0 (line-web-04b r3 F1).
 * A box marked `required` is refused by the browser and passes. */
export function textBlankIsZeroBoxes(source: string): number[] {
  const lines: number[] = [];
  for (const match of source.matchAll(/type="number"/g)) {
    const start = source.lastIndexOf("<input", match.index);
    const end = source.indexOf("/>", match.index);
    if (start < 0 || end < 0) continue;
    const tag = source.slice(start, end);
    const bound = /value=\{([^}]*)\}/.exec(tag)?.[1].trim();
    if (!bound || /\brequired\b/.test(tag)) continue;
    const x = escape(bound);
    if (!new RegExp(`(?:Number|parseInt|parseFloat)\\(\\s*${x}\\s*(?:\\|\\||[,)])|${x}\\s*\\|\\|\\s*0\\b`).test(source)) continue;
    const zero = new RegExp(`${x}\\)?\\s*\\|\\|\\s*0\\b`).test(source);
    const checked = new RegExp([`${x}(?:\\.trim\\(\\))?\\s*[!=]==?\\s*(?:""|'')`, `${x}\\.trim\\(\\)`, `!${x}(?![\\w.])`, `${x}\\s*(?:\\?|&&)`,
      `parseIntegerDraft\\(\\s*${x}`, `Number\\(${x}\\)\\s*&&`, `Number\\(${x}\\)\\s*\\|\\|\\s*[1-9]`].join("|")).test(source);
    if (zero || !checked) lines.push(source.slice(0, match.index).split("\n").length);
  }
  return lines;
}

/** Reviewed by hand: each converts on saving but refuses a blank through a range check the pattern cannot see. */
const REVIEWED_TEXT_BOXES: Record<string, string> = {
  "features/spaceDisplay/DisplayConfigFields.tsx": "within(...) needs 10-600 and 5-120, so a blank (0) is refused",
  "features/staff/QuantityStepper.tsx": "reads its value with typedNumberOrNaN (empty or unreadable is NaN); each caller is listed in STEPPER_CALLERS",
  "features/staff/eventCredentials/designer/PageAndSample.tsx": "valid needs 100-420; a blank reverts on blur",
  "features/staff/platformSpaces/ScheduleDialog.tsx": "canSubmit needs grace days of 1 or more",
};

it("r3 F1: the guard spots a text box converted on saving, and passes one that is checked or required", () => {
  expect(textBlankIsZeroBoxes(`<input type="number" value={draft.price} />; save(Number(draft.price))`)).toEqual([1]);
  expect(textBlankIsZeroBoxes(`<input type="number" value={minutes} />; save(Number(minutes || 0))`)).toEqual([1]);
  expect(textBlankIsZeroBoxes(`<input type="number" value={draft.price} />; ok = draft.price.trim() !== ""; save(Number(draft.price))`)).toEqual([]);
  expect(textBlankIsZeroBoxes(`<input type="number" required value={minutes} />; save(Number(minutes || 0))`)).toEqual([]);
});

it("r3 F1: no number box kept as text saves an emptied value as 0 (decision 2273)", () => {
  const root = join(process.cwd(), "src");
  const offenders = walk(root).flatMap(path => {
    const name = relative(root, path).replace(/\\/g, "/");
    return name in REVIEWED_TEXT_BOXES ? [] : textBlankIsZeroBoxes(readFileSync(path, "utf8")).map(line => `${name}:${line}`);
  });
  expect(offenders).toEqual([]);
}, 30_000);

it("the guard spots a box that turns an emptied value into 0, and passes one that refuses it", () => {
  expect(blankIsZeroBoxes(`<input type="number" value={n} onChange={e => set(Number(e.target.value))} />`)).toEqual([1]);
  expect(blankIsZeroBoxes(`<input type="number" value={n} onChange={e => set(Math.max(0, Number(e.target.value) || 0))} />`)).toEqual([1]);
  expect(blankIsZeroBoxes(`<input type="number" value={n} onChange={e => set(e.target.value === "" ? null : Number(e.target.value))} />`)).toEqual([]);
  expect(blankIsZeroBoxes(`<NumberInput value={n} onChange={set} />`)).toEqual([]);
});

it("no number box in the product saves an emptied value as 0 (decision 2273)", () => {
  const root = join(process.cwd(), "src");
  const offenders = walk(root).flatMap(path => blankIsZeroBoxes(readFileSync(path, "utf8")).map(line => `${relative(root, path)}:${line}`));
  expect(offenders).toEqual([]);
}, 30_000);

// ---- Decision 2326 (line-web-04b r4): one reader for every typed number ----------------------------------------------

function braced(source: string, from: number): string {
  let depth = 0;
  for (let at = from; at < source.length; at++) {
    if (source[at] === "{") depth++;
    else if (source[at] === "}" && --depth === 0) return source.slice(from + 1, at);
  }
  return "";
}
const attribute = (tag: string, name: string) => { const at = tag.search(new RegExp(`\\s${name}=\\{`)); return at < 0 ? null : braced(tag, tag.indexOf("{", at)); };
const RAW_IN_HANDLER = /\b(?:Number|parseInt|parseFloat)\(\s*[\w.]*(?:target|currentTarget)\.value|\.valueAsNumber|(?:^|[^\w)\].])\+\s*\w+\.(?:target|currentTarget)\.value/;
/** The value a box is bound to, without what only changes how it is shown (line-web-04b r6): a conversion of `x` still counts
 * when the box shows `shownBoxText(x)`, `x.replace("\u0000", "")` or `x ?? ""`. */
const shownValue = (bound: string) => bound.replace(/^shownBoxText\((.*)\)$/s, "$1").replace(/\.replace\("\\u0000", ""\)$/, "").replace(/\s*\?\?\s*(?:""|'')$/, "").trim();
const DEFAULT_IN_HANDLER = /(?:\|\||\?\?)\s*(?:0|"0"|'0')(?![\w.])/;

function numberTags(source: string): { name: string; tag: string; line: number }[] {
  return [...source.matchAll(/<(input|QuantityStepper)\b/g)].flatMap(match => {
    let depth = 0;
    let end = source.length;
    for (let at = match.index; at < source.length; at++) {
      if (source[at] === "{") depth++;
      else if (source[at] === "}") depth--;
      else if (source[at] === ">" && depth === 0) { end = at; break; }
    }
    const tag = source.slice(match.index, end);
    if (match[1] === "input" && !/type="number"|inputMode="(?:numeric|decimal)"/.test(tag)) return [];
    return [{ name: match[1], tag, line: source.slice(0, match.index).split("\n").length }];
  });
}

/**
 * Every number box (type="number", inputMode numeric or decimal, or a QuantityStepper) whose typed text is turned
 * into a number other than by the shared reader in lib/typedNumber.ts: Number, parseInt, parseFloat, unary plus or
 * valueAsNumber on the text, or a `|| 0`, `|| "0"` or `?? 0` default, in its handler or anywhere on its bound value.
 */
export function unreadNumberBoxes(source: string): { line: number; key: string }[] {
  const found: { line: number; key: string }[] = [];
  for (const { tag, line } of numberTags(source)) {
    const handler = attribute(tag, "onChange") ?? attribute(tag, "onValueChange") ?? "";
    const bound = (attribute(tag, "value") ?? "").trim();
    let converted = RAW_IN_HANDLER.test(handler) || DEFAULT_IN_HANDLER.test(handler);
    const plain = shownValue(bound);
    if (!converted && /^[\w.[\]]+$/.test(plain)) {
      const x = escape(plain);
      converted = new RegExp(`\\b(?:Number|parseInt|parseFloat)\\(\\s*${x}(?![\\w.[])|(?:^|[^\\w)\\].])\\+${x}(?![\\w.[])|(?<![\\w.])${x}(?:\\.trim\\(\\))?\\)?\\s*(?:\\|\\||\\?\\?)\\s*(?:0|"0"|'0')(?![\\w.])`, "m").test(source);
    }
    if (converted) found.push({ line, key: bound });
  }
  return found;
}

/**
 * Boxes found when the r4 guard was written and not yet moved to the reader or reviewed one by one. They are OPEN
 * work (line-web-04b r5), not accepted: no reason is claimed for them. The list may only shrink; a new box fails.
 */
const OPEN_FOR_REVIEW: Record<string, string> = {
  "features/staff/panels/machine/SharedConsumablesSection.tsx#quantityDelta": "value converted elsewhere",
};

it("r4: the guard flags the old day pass, filament, opening balance and refund fee boxes, and passes the reader", () => {
  expect(unreadNumberBoxes(`<input inputMode="decimal" value={draft.amount} onChange={e => set("amount", e.target.value)} />; body = { amount: draft.amount.trim() || "0" }`)).toHaveLength(1);
  expect(unreadNumberBoxes(`<input type="number" value={thresholdInput} onChange={e => setThresholdInput(e.target.value)} />; const normalizedThreshold = thresholdInput.trim() || "0";`)).toHaveLength(1);
  expect(unreadNumberBoxes(`<input inputMode="decimal" value={form.cash_amount} onChange={e => set(e.target.value)} />; cash_amount: form.cash_amount.trim() || "0"`)).toHaveLength(1);
  expect(unreadNumberBoxes(`<input inputMode="decimal" value={form.fee} onChange={e => set(e.target.value)} />; enteredAmount(form.fee.trim() || "0", stored, 2)`)).toHaveLength(1);
  expect(unreadNumberBoxes(`<input type="number" value={n} onChange={e => set(e.target.valueAsNumber)} />`)).toHaveLength(1);
  expect(unreadNumberBoxes(`<QuantityStepper value={q} onValueChange={v => set(+v)} />; send(parseInt(q))`)).toHaveLength(1);
  expect(unreadNumberBoxes(`<input type="number" value={n} onChange={e => set(e.target.value)} />; send(n ?? 0)`)).toHaveLength(1);
  expect(unreadNumberBoxes(`<input inputMode="decimal" value={draft.amount} onChange={e => set(e.target.value)} />; enteredAmount(draft.amount, stored, 2)`)).toEqual([]);
  expect(unreadNumberBoxes(`<input type="number" value={n} onChange={e => set(numberFromInput(boxText(e.target)))} />`)).toEqual([]);
});

it("r6: a box that shows its text without the unreadable mark is still checked for conversions", () => {
  expect(unreadNumberBoxes(`<input type="number" value={shownBoxText(form.days)} onChange={e => set(boxText(e.target))} />; send(Number(form.days))`)).toHaveLength(1);
  expect(unreadNumberBoxes(`<input type="number" value={days.replace("\\u0000", "")} onChange={e => set(boxText(e.target))} />; send(Number(days) || 0)`)).toHaveLength(1);
  expect(unreadNumberBoxes(`<input type="number" value={shownBoxText(days)} onChange={e => set(boxText(e.target))} />; send(parseIntegerDraft(days, 1).value)`)).toEqual([]);
  // A stored field whose name only ends like the box's own is another value.
  expect(unreadNumberBoxes(`<input type="number" value={shownBoxText(days)} onChange={e => set(boxText(e.target))} />; shown = policy.effective_days ?? 0`)).toEqual([]);
  expect(unreadNumberBoxes(`<input type="number" value={days} onChange={e => set(e.target.value)} />; send(days || 0)`)).toHaveLength(1);
});

it("r4: every number box reads typed text through lib/typedNumber.ts (decision 2326)", () => {
  const root = join(process.cwd(), "src");
  const found = new Set<string>();
  const offenders = walk(root).flatMap(path => {
    const name = relative(root, path).replace(/\\/g, "/");
    return unreadNumberBoxes(readFileSync(path, "utf8")).flatMap(({ line, key }) => {
      const id = `${name}#${key}`;
      found.add(id);
      return id in OPEN_FOR_REVIEW ? [] : [`${name}:${line} (${key})`];
    });
  });
  expect(offenders).toEqual([]);
  // A box moved to the reader leaves the list in the same commit, so the list never claims more than is true.
  expect(Object.keys(OPEN_FOR_REVIEW).filter(id => !found.has(id))).toEqual([]);
}, 30_000);

/** Each QuantityStepper caller and why an emptied box (which a browser also gives for unreadable text) is safe. */
const STEPPER_CALLERS: Record<string, string> = {
  "features/kiosk/KioskReturnLines.tsx": "countedReturn (kioskReturns.ts) reads an empty count line as NaN and returns null, so nothing is sent",
  "features/staff/DirectLoanIssueFields.tsx": "parseIntegerDraft names an empty count at the line and quantitiesValid (DirectLoans.tsx) stops the handout (r6)",
  "features/staff/DirectLoanReturnModal.tsx": "updateQty holds NaN (typedNumberOrNaN) and itemsValid refuses it",
  "features/staff/handover/DirectHandoverWizard.tsx": "parseIntegerDraft reads every picked tool; an empty count keeps Next and Confirm off (r6)",
  "features/staff/handover/HandoverItems.tsx": "an empty box is held as NaN and the resolutions check refuses it",
  "features/staff/panels/InventoryWorkspace.tsx": "parseIntegerDraft reads both counts; an empty one disables Add and Move to fix (r6)",
  "features/staff/panels/NeedsFixShelf.tsx": "typedNumberOrNaN; valid() refuses NaN, so Repaired and Scrap stay disabled (r6)",
  "features/staff/panels/QueuesAcceptModal.tsx": "an empty line is held as NaN and blocks Accept",
  "features/staff/panels/QueuesAssignIssueModal.tsx": "issue and broken counts are held as NaN and submitAssign refuses them",
  "features/staff/panels/QueuesReturnRequestModal.tsx": "counts are held as NaN; submitReturn refuses one on any line before lines with nothing to resolve are left out (r5 F1)",
  "features/staff/panels/StocktakeCountSection.tsx": "parseIntegerDraft names an empty count at the box and canSave refuses it",
  "features/staff/panels/StockTransferPanel.tsx": "typedNumberOrNaN in useStockTransfer; submit refuses a line that is not a whole number of 1 or more (r6)",
};

it("r4: every QuantityStepper caller is listed with its reason", () => {
  const root = join(process.cwd(), "src");
  const callers = walk(root).filter(path => /<QuantityStepper\b/.test(readFileSync(path, "utf8")))
    .map(path => relative(root, path).replace(/\\/g, "/")).filter(name => name !== "features/staff/QuantityStepper.tsx");
  expect(callers.sort()).toEqual(Object.keys(STEPPER_CALLERS).sort());
}, 30_000);

/**
 * r6: every number box that hands its raw text on. A type="number" box must read it in its own handler (`boxText`, or
 * NumberInput, OptionalNumberInput, NumberTextInput), because the browser gives "" for text it cannot read. A text box
 * may also be read later, with the shared reader in the same file. Whatever reads it elsewhere is listed with where.
 */
const READS_BOX = /\b(?:boxText|numberFromInput|numberDraft|readTypedNumber|readTypedAmount|parseIntegerDraft|typedNumberOrNaN|enteredAmount|typedToMinor)\(/;
const SHARED_READER = /\b(?:readTypedNumber|readTypedAmount|parseIntegerDraft|typedNumberOrNaN|enteredAmount|typedToMinor|normalizeDecimalAmount|numberTextProblem)\(/;
export function rawNumberBoxes(source: string): { line: number; key: string }[] {
  return numberTags(source).flatMap(({ name, tag, line }) => {
    if (name !== "input" || READS_BOX.test(attribute(tag, "onChange") ?? "")) return [];
    if (!/type="number"/.test(tag) && SHARED_READER.test(source)) return [];
    return [{ line, key: (attribute(tag, "value") ?? "").trim() }];
  });
}

/** Files whose raw boxes were reviewed one by one (line-web-04b r6), each with what refuses unreadable text. */
const REVIEWED_RAW_BOXES: Record<string, { boxes: string[]; reason: string }> = {
  "components/card-designer/inspectorFields.tsx": { boxes: ["draft"], reason: "commit reads it with numberFromInput; empty or unreadable text goes back to the saved value" },
  "components/layouts/KioskPin.tsx": { boxes: ["pin"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "components/print-layout/PositionedLayoutEditor.tsx": { boxes: ["draft"], reason: "on leaving, an empty or unreadable box goes back to the saved value" },
  "features/auth/AccountRestorePhone.tsx": { boxes: ["code"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/auth/PasswordRecoveryFlow.tsx": { boxes: ["code"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/auth/PhoneSignInStep.tsx": { boxes: ["code"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/auth/StaffInvitationAcceptPage.tsx": { boxes: ["code"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/deployment/EmailTransportFields.tsx": { boxes: ["form.port"], reason: "emailValidation: only digits from 1 to 65535 pass" },
  "features/donations/GiverFieldsets.tsx": { boxes: ["value.email_code ?? \"\""], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/finance/CollectionSheetGrid.tsx": { boxes: ["row.payment"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/finance/FinanceEventPicker.tsx": { boxes: ["value"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/finance/PlanSacField.tsx": { boxes: ["value"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/finance/TaxSettings.tsx": { boxes: ["rate"], reason: "validRate: 0 to 100 with two decimals after a comma or a point; a rate is never in thousands" },
  "features/forms/QuizAttempts.tsx": { boxes: ["scores[q.id] ?? \"\""], reason: "validScore: only digits up to the question's points pass" },
  "features/guestPasses/staff/GuestPassIssueDialog.tsx": { boxes: ["sponsor"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/members/MemberAuthPanel.tsx": { boxes: ["verificationCode"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/members/MemberPhoneVerification.tsx": { boxes: ["code"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/members/accountLink/AccountLinkSteps.tsx": { boxes: ["fields.otp", "fields.survivorCode", "fields.sourceCode"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/notifications/ConnectChannel.tsx": { boxes: ["code"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/shop/GuestIdentityFields.tsx": { boxes: ["value.code"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/shop/ShopCartLines.tsx": { boxes: ["typed ?? String(quantity)"], reason: "keeps only digits; an empty box goes back to the count in the cart" },
  "features/staff/BackupScheduleSettings.tsx": { boxes: ["text"], reason: "parseIntegerDraft reads the kept text; unreadable text arrives empty and is refused" },
  "features/staff/BookingPassDesigner.tsx": { boxes: ["text(key)"], reason: "parseIntegerDraft reads the kept text; unreadable text arrives empty and is refused" },
  "features/staff/LoanReservationPolicySettings.tsx": { boxes: ["form[field]"], reason: "parseIntegerDraft reads the kept text; unreadable text arrives empty and is refused" },
  "features/staff/MembershipPlanPaymentRenewalFields.tsx": { boxes: ["value.renewal_extra_grace_days", "value.into_value"], reason: "only digits pass its check before saving, so other text is refused at the box" },
  "features/staff/MembershipPlansSection.tsx": { boxes: ["form.custom_days", "form.amount"], reason: "planAmount reads the amount with the shared reader; custom days: only digits pass its check before saving, so other text is refused at the box" },
  "features/staff/QuantityStepper.tsx": { boxes: ["value"], reason: "reads its value with typedNumberOrNaN; its callers are listed in STEPPER_CALLERS" },
  "features/staff/analytics/GrafanaSettings.tsx": { boxes: ["orgId"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/staff/membershipLifecycle/MemberLifecycleDetails.tsx": { boxes: ["form.state_code"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/staff/panels/AuditLogFilters.tsx": { boxes: ["filters.makerspace", "filters.actor"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/staff/panels/QrTools.tsx": { boxes: ["assetCount"], reason: "useQrBatchBuilder reads it with parseIntegerDraft; otherwise Generate stays off" },
  "features/staff/panels/machine/typeWizard/ConsumableRowEditor.tsx": { boxes: ["draft.unit_price"], reason: "unitPrice (profileDraft.ts) reads it with the shared reader" },
  "features/staff/platformSpaces/LimitDefaultsSection.tsx": { boxes: ["value"], reason: "validInput: only digits pass its check before saving, so other text is refused at the box" },
  "features/staff/platformSpaces/LimitRowView.tsx": { boxes: ["value"], reason: "validInput: only digits pass its check before saving, so other text is refused at the box" },
  "features/staff/pricing/DiscountEditor.tsx": { boxes: ["form.value"], reason: "discountForm.ts reads it with the shared reader" },
  "features/staff/pricing/PricingLendingFields.tsx": { boxes: ["lending.deposit_amount", "lending.late_per_day", "lending.late_cap", "lending.grace_days"], reason: "pricingDraft.ts reads it with the shared reader" },
  "features/staff/pricing/PricingRateRows.tsx": { boxes: ["line.amount", "line.cap", "line.grace_units", "line.billing_increment", "line.minimum"], reason: "pricingDraft.ts reads it with the shared reader" },
  "features/staff/refunds/RefundDecisionDialog.tsx": { boxes: ["amount"], reason: "refundAmount (PaymentRefundDialog.tsx) reads it with the shared reader" },
  "features/staff/shop/ShopVariantsEditor.tsx": { boxes: ["row.linked_product_id"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/staff/sponsors/DonationSettingsForm.tsx": { boxes: ["form.minimum_amount"], reason: "typedAmountOrNull (AmountListField.tsx) reads it with the shared reader" },
  "features/supervised-sessions/SupervisedMachineSelect.tsx": { boxes: ["value"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/supervised-sessions/SuperviseePeoplePicker.tsx": { boxes: ["value"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
  "features/walletCredentials/WalletCredentialForms.tsx": { boxes: ["form.google_issuer_id"], reason: "a code, a PIN or an id, not an amount or a count: it is compared as text" },
};

it("r6: the guard flags the old campaign goal, usage log and price boxes, and passes the shared ones", () => {
  expect(rawNumberBoxes(`<input type="number" value={form.goal_amount} onChange={e => set("goal_amount", e.target.value)} />; save(form)`)).toHaveLength(1);
  expect(rawNumberBoxes(`<input type="number" value={price} onChange={e => setPrice(e.target.value)} />; send(price ? { price } : {})`)).toHaveLength(1);
  expect(rawNumberBoxes(`<input inputMode="decimal" value={line.amount} onChange={e => onChange({ amount: e.target.value })} />`)).toHaveLength(1);
  expect(rawNumberBoxes(`<input inputMode="decimal" value={amount} onChange={set("amount")} />`)).toHaveLength(1);
  // The browser gives "" for unreadable text, so a reader elsewhere in the file does not help a type="number" box.
  expect(rawNumberBoxes(`<input type="number" value={n} onChange={e => setN(e.target.value)} />; readTypedNumber(n)`)).toHaveLength(1);
  expect(rawNumberBoxes(`<input inputMode="decimal" value={n} onChange={e => setN(e.target.value)} />; readTypedAmount(n, currency)`)).toEqual([]);
  expect(rawNumberBoxes(`<input type="number" value={shownBoxText(n)} onChange={e => setN(boxText(e.target))} />`)).toEqual([]);
  expect(rawNumberBoxes(`<NumberTextInput money value={n} onChange={setN} />`)).toEqual([]);
});

it("r6: every number box goes through the shared reader or is listed with what refuses unreadable text", () => {
  const root = join(process.cwd(), "src");
  const found = new Set<string>();
  const offenders = walk(root).flatMap(path => {
    const name = relative(root, path).replace(/\\/g, "/");
    return rawNumberBoxes(readFileSync(path, "utf8")).flatMap(({ line, key }) => {
      found.add(`${name}#${key}`);
      return REVIEWED_RAW_BOXES[name]?.boxes.includes(key) ? [] : [`${name}:${line} (${key})`];
    });
  });
  expect(offenders).toEqual([]);
  expect(Object.entries(REVIEWED_RAW_BOXES).flatMap(([name, { boxes }]) => boxes.map(key => `${name}#${key}`)).filter(id => !found.has(id))).toEqual([]);
}, 30_000);
