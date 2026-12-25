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
  "features/staff/panels/LinkedConsumableUse.tsx": "begin() refuses an amount below 1",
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
const DEFAULT_IN_HANDLER = /(?:\|\||\?\?)\s*(?:0|"0"|'0')(?![\w.])/;

/**
 * Every number box (type="number", inputMode numeric or decimal, or a QuantityStepper) whose typed text is turned
 * into a number other than by the shared reader in lib/typedNumber.ts: Number, parseInt, parseFloat, unary plus or
 * valueAsNumber on the text, or a `|| 0`, `|| "0"` or `?? 0` default, in its handler or anywhere on its bound value.
 */
export function unreadNumberBoxes(source: string): { line: number; key: string }[] {
  const found: { line: number; key: string }[] = [];
  for (const match of source.matchAll(/<(input|QuantityStepper)\b/g)) {
    let depth = 0;
    let end = source.length;
    for (let at = match.index; at < source.length; at++) {
      if (source[at] === "{") depth++;
      else if (source[at] === "}") depth--;
      else if (source[at] === ">" && depth === 0) { end = at; break; }
    }
    const tag = source.slice(match.index, end);
    if (match[1] === "input" && !/type="number"|inputMode="(?:numeric|decimal)"/.test(tag)) continue;
    const handler = attribute(tag, "onChange") ?? attribute(tag, "onValueChange") ?? "";
    const bound = (attribute(tag, "value") ?? "").trim();
    let converted = RAW_IN_HANDLER.test(handler) || DEFAULT_IN_HANDLER.test(handler);
    if (!converted && /^[\w.[\]]+$/.test(bound)) {
      const x = escape(bound);
      converted = new RegExp(`\\b(?:Number|parseInt|parseFloat)\\(\\s*${x}(?![\\w.[])|(?:^|[^\\w)\\].])\\+${x}(?![\\w.[])|${x}(?:\\.trim\\(\\))?\\)?\\s*(?:\\|\\||\\?\\?)\\s*(?:0|"0"|'0')(?![\\w.])`, "m").test(source);
    }
    if (converted) found.push({ line: source.slice(0, match.index).split("\n").length, key: bound });
  }
  return found;
}

/**
 * Boxes found when the r4 guard was written and not yet moved to the reader or reviewed one by one. They are OPEN
 * work (line-web-04b r5), not accepted: no reason is claimed for them. The list may only shrink; a new box fails.
 */
const OPEN_FOR_REVIEW: Record<string, string> = {
  "features/community/member/VolunteerLog.tsx#form.minutes": "value converted elsewhere",
  "features/community/staff/VolunteerQueue.tsx#log.member": "value converted elsewhere",
  "features/community/staff/VolunteerQueue.tsx#log.minutes": "value converted elsewhere",
  "features/events/reimbursements/ClaimLineEditor.tsx#line.lodging_nights ?? \"\"": "handler converts",
  "features/forms/QuestionEditor.tsx#q.bounds?.[key] ?? \"\"": "handler converts",
  "features/forms/QuestionLimits.tsx#text": "handler converts",
  "features/forms/QuizQuestionEditor.tsx#rule.tolerance ?? \"\"": "handler converts",
  "features/forms/QuizSettingsEditor.tsx#value.max_attempts ?? \"\"": "handler converts",
  "features/incidents/IncidentFields.tsx#draft.links[key]": "value converted elsewhere",
  "features/kiosk/KioskOnlineHandover.tsx#requestId": "value converted elsewhere",
  "features/members/apiAccess/PersonalApiAccessPage.tsx#days": "value converted elsewhere",
  "features/members/MemberAdmission.tsx#requestId": "value converted elsewhere",
  "features/members/MemberVerifierPanel.tsx#membershipId": "value converted elsewhere",
  "features/notifications/ChannelSetupForm.tsx#draft.quotas[key] ?? \"\"": "handler converts",
  "features/printing/PublicPrintRequestForm.tsx#form.quantity": "handler converts",
  "features/publicPages/PageSectionForm.tsx#section.payload[key] ?? \"\"": "handler converts",
  "features/shop/ShopVariantPicker.tsx#quantity": "handler converts",
  "features/spaceDisplay/DisplayConfigFields.tsx#draft.refresh": "value converted elsewhere",
  "features/spaceDisplay/DisplayConfigFields.tsx#draft.rotation": "value converted elsewhere",
  "features/spaceDisplay/PublicPageSettings.tsx#refresh": "value converted elsewhere",
  "features/staff/AbandonedUploadCleanupSection.tsx#days": "value converted elsewhere",
  "features/staff/analytics/AnalyticsSettings.tsx#row.id": "value converted elsewhere",
  "features/staff/eligibility/RuleEditor.tsx#rule.min_age ?? \"\"": "handler converts",
  "features/staff/eligibility/RuleEditor.tsx#rule.member_priority_days ?? \"\"": "handler converts",
  "features/staff/eventCredentials/designer/PageAndSample.tsx#draft": "value converted elsewhere",
  "features/staff/eventEquipment/EventReturnWindowField.tsx#value": "value converted elsewhere",
  "features/staff/EventFieldGroups.tsx#values.cancellation_cutoff_hours ?? \"\"": "handler converts",
  "features/staff/eventParticipation/CheckInListRow.tsx#registration": "value converted elsewhere",
  "features/staff/EventRegisterMember.tsx#memberId": "value converted elsewhere",
  "features/staff/eventReimbursements/PolicyFields.tsx#value.award_accept_days": "handler converts",
  "features/staff/eventReimbursements/PolicyFields.tsx#": "handler converts",
  "features/staff/eventReimbursements/RequiredSubmissionField.tsx#value.required_submission_stage ?? 1": "handler converts",
  "features/staff/EventSeriesForm.tsx#values.registration_cutoff_lead_minutes ?? \"\"": "handler converts",
  "features/staff/EventSeriesForm.tsx#values.cancellation_cutoff_hours ?? \"\"": "handler converts",
  "features/staff/EventWebsiteLayout.tsx#venue[key] ?? \"\"": "handler converts",
  "features/staff/EvidenceRetentionPanel.tsx#days": "value converted elsewhere",
  "features/staff/hackathonAdmission/HackathonConfigPanel.tsx#draft.offer_capacity ?? ''": "handler converts",
  "features/staff/hackathonAdmission/HackathonConfigPanel.tsx#draft.storage_budget_bytes ? Math.round(draft.storage_budget_bytes / MEGABYTE * 100) / 100 : ''": "handler converts",
  "features/staff/MakerspaceBookingRulesSettings.tsx#draft[key]": "value converted elsewhere",
  "features/staff/MakerspaceGeofenceSettings.tsx#radius": "value converted elsewhere",
  "features/staff/MembershipAdmissionSettings.tsx#value.joining_fee": "value converted elsewhere",
  "features/staff/membershipLifecycle/InviteLinksManager.tsx#maxUses": "value converted elsewhere",
  "features/staff/membershipLifecycle/RenewalDesk.tsx#days": "value converted elsewhere",
  "features/staff/mentorDesk/RoleLifecycleActions.tsx#reference": "value converted elsewhere",
  "features/staff/mentorDesk/RoleLifecycleActions.tsx#doneReference": "value converted elsewhere",
  "features/staff/mentorDesk/VolunteerManager.tsx#minutes": "value converted elsewhere",
  "features/staff/notificationDestinations/RotateSigningSecret.tsx#grace": "value converted elsewhere",
  "features/staff/OrganizationHoursBankEditor.tsx#hours": "value converted elsewhere",
  "features/staff/panels/Categories.tsx#form.display_order": "value converted elsewhere",
  "features/staff/panels/ConsumablesPanel.tsx#quantity": "value converted elsewhere",
  "features/staff/panels/InventoryWorkspace.tsx#toBuyQty": "value converted elsewhere",
  "features/staff/panels/InventoryWorkspace.tsx#stock.fixQty": "value converted elsewhere",
  "features/staff/panels/LinkedConsumableUse.tsx#quantity": "value converted elsewhere",
  "features/staff/panels/machine/adapters/ShelfWalk.tsx#seconds": "handler converts",
  "features/staff/panels/machine/BatchDialogs.tsx#plan.estimated_minutes": "value converted elsewhere",
  "features/staff/panels/machine/BatchDialogs.tsx#minutes": "value converted elsewhere",
  "features/staff/panels/machine/BatchDialogs.tsx#quantity": "value converted elsewhere",
  "features/staff/panels/machine/CertificationTypeForm.tsx#value.validity_days ?? \"\"": "handler converts",
  "features/staff/panels/machine/MachineReminderPolicy.tsx#draft[field] ?? \"\"": "handler converts",
  "features/staff/panels/machine/MaintenanceMeterFields.tsx#value.job_count ?? \"\"": "handler converts",
  "features/staff/panels/machine/sessions/SessionSettingsEditor.tsx#minutes": "value converted elsewhere",
  "features/staff/panels/machine/sessions/StaffSessionCard.tsx#minutes": "value converted elsewhere",
  "features/staff/panels/machine/SharedConsumablesSection.tsx#quantityDelta": "value converted elsewhere",
  "features/staff/panels/machine/typeWizard/IntakeFieldsEditor.tsx#row.min ?? \"\"": "handler converts",
  "features/staff/panels/machine/typeWizard/IntakeFieldsEditor.tsx#row.max ?? \"\"": "handler converts",
  "features/staff/panels/machine/typeWizard/SpecMaintenance.tsx#Number.isNaN(item.interval) ? \"\" : item.interval": "handler converts",
  "features/staff/panels/machine/typeWizard/SpecSections.tsx#value ?? \"\"": "handler converts",
  "features/staff/panels/MarkBoughtDialog.tsx#form.amount": "value converted elsewhere",
  "features/staff/panels/MarkBoughtDialog.tsx#form.refill_amount": "value converted elsewhere",
  "features/staff/panels/OperationsReports.tsx#months": "value converted elsewhere",
  "features/staff/panels/ProcurementPanel.tsx#form.quantity": "value converted elsewhere",
  "features/staff/panels/ProcurementPanel.tsx#form.estimated_unit_cost": "value converted elsewhere",
  "features/staff/panels/ProcurementPanel.tsx#form.actual_unit_cost": "value converted elsewhere",
  "features/staff/panels/RefillConsumableDialog.tsx#amount": "value converted elsewhere",
  "features/staff/panels/ScannerUnknownCode.tsx#quantity": "value converted elsewhere",
  "features/staff/panels/StocktakeDiscipline.tsx#draft.variance_threshold ?? \"\"": "handler converts",
  "features/staff/platformConsole/offsite/OffsiteDestinationForm.tsx#form.retention_days": "value converted elsewhere",
  "features/staff/platformParity/DrillSettingsForm.tsx#days": "value converted elsewhere",
  "features/staff/platformSpaces/BillingSettingsSection.tsx#grace": "value converted elsewhere",
  "features/staff/platformSpaces/BulkLimitsApply.tsx#change.value": "value converted elsewhere",
  "features/staff/platformSpaces/InvoiceDialogs.tsx#form.amount": "value converted elsewhere",
  "features/staff/platformSpaces/ScheduleDialog.tsx#grace": "value converted elsewhere",
  "features/staff/PlatformStripeConnectPanel.tsx#feeBps": "value converted elsewhere",
  "features/staff/repairs/ServiceStateDialog.tsx#quantity": "value converted elsewhere",
  "features/staff/security/SecurityValueControl.tsx#draft": "value converted elsewhere",
  "features/staff/shop/ShopBundleParts.tsx#part.quantity": "handler converts",
  "features/staff/shop/ShopStockDialog.tsx#value": "value converted elsewhere",
  "features/staff/sponsors/TiersEditor.tsx#form.rank": "value converted elsewhere",
  "features/staff/StaffEquipmentProposal.tsx#quantities[row.id] ?? 1": "handler converts",
  "features/staff/units/UnitEditDialog.tsx#order": "value converted elsewhere",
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
  "features/staff/DirectLoanIssueFields.tsx": "OPEN (r5): not yet reviewed",
  "features/staff/DirectLoanReturnModal.tsx": "updateQty holds NaN (typedNumberOrNaN) and itemsValid refuses it",
  "features/staff/handover/DirectHandoverWizard.tsx": "OPEN (r5): not yet reviewed",
  "features/staff/handover/HandoverItems.tsx": "an empty box is held as NaN and the resolutions check refuses it",
  "features/staff/panels/InventoryWorkspace.tsx": "OPEN (r5): toBuyQty and stock.fixQty are in OPEN_FOR_REVIEW",
  "features/staff/panels/NeedsFixShelf.tsx": "OPEN (r5): not yet reviewed",
  "features/staff/panels/QueuesAcceptModal.tsx": "an empty line is held as NaN and blocks Accept",
  "features/staff/panels/QueuesAssignIssueModal.tsx": "issue and broken counts are held as NaN and submitAssign refuses them",
  "features/staff/panels/QueuesReturnRequestModal.tsx": "counts are held as NaN and submitReturn refuses them",
  "features/staff/panels/StocktakeCountSection.tsx": "parseIntegerDraft names an empty count at the box and canSave refuses it",
  "features/staff/panels/StockTransferPanel.tsx": "OPEN (r5): not yet reviewed",
};

it("r4: every QuantityStepper caller is listed with its reason", () => {
  const root = join(process.cwd(), "src");
  const callers = walk(root).filter(path => /<QuantityStepper\b/.test(readFileSync(path, "utf8")))
    .map(path => relative(root, path).replace(/\\/g, "/")).filter(name => name !== "features/staff/QuantityStepper.tsx");
  expect(callers.sort()).toEqual(Object.keys(STEPPER_CALLERS).sort());
}, 30_000);
