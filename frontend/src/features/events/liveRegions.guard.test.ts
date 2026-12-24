// @vitest-environment node
import { join } from "node:path";
import { expect, it } from "vitest";
import { conditionalStatusSites, countConditionalStatus } from "../../test/liveRegionScan";

/**
 * Reviewed exceptions, each with its reason. May only shrink. The rest of `src/` is held by `test/liveRegions.guard`.
 * aud-a11y-r3 F1: the scan runs over all of `src/` (so a caller outside `features/events` counts) and takes any early
 * `return` and components mounted conditionally by another file; most new rows are of that kind.
 */
const EMPTY = "The node mounts empty (or sr-only and empty) and a later result fills it, so the result is read.";
const PAGE = "Its first text is part of the screen that opens with it; each later change is read because the node exists.";
const REVIEWED: Record<string, { sites: number; why: string }> = {
  "OrganizationEventAdmission.tsx": { sites: 1, why: EMPTY },
  "contributions/HelpDetail.tsx": { sites: 1, why: PAGE },
  "contributions/HelpQueue.tsx": { sites: 1, why: PAGE },
  "eventPresentation/CertificateFileCheck.tsx": { sites: 1, why: EMPTY },
  "eventPresentation/CertificateVerificationPage.tsx": { sites: 1, why: "An sr-only node mounts in the not-loaded branch while the lookup runs and is filled when the lookup says the certificate is missing." },
  "eventPresentation/LiveTicketState.tsx": { sites: 1, why: "The ticket's check-in state is the page; the change to Checked in is read because the node exists." },
  "eventPresentation/PhotoChoice.tsx": { sites: 1, why: EMPTY },
  "hackathonAdmission/ApplicationEditor.tsx": { sites: 1, why: EMPTY },
  "hackathonAdmission/ApplicationStatus.tsx": { sites: 1, why: PAGE },
  "hackathonAdmission/TeamEditor.tsx": { sites: 1, why: EMPTY },
  "hackathonGallery/GalleryCard.tsx": { sites: 1, why: EMPTY },
  "hackathonGallery/GalleryPrivacy.tsx": { sites: 2, why: EMPTY },
  "hackathonGallery/GallerySearchBar.tsx": { sites: 1, why: PAGE },
  "hackathonGallery/ResumeSharing.tsx": { sites: 1, why: EMPTY },
  "hackathonSubmissions/AssetPreview.tsx": { sites: 1, why: EMPTY },
  "hackathonSubmissions/OriginalVideo.tsx": { sites: 1, why: EMPTY },
  "hackathonSubmissions/TextTablePreview.tsx": { sites: 1, why: EMPTY },
  "hackathonSubmissions/UploadEditor.tsx": { sites: 1, why: EMPTY },
  "participation/AttendanceReplyPage.tsx": { sites: 1, why: PAGE },
  "participation/CrewSignupPage.tsx": { sites: 1, why: EMPTY },
  "peoplesChoice/PeoplesChoiceVoting.tsx": { sites: 1, why: EMPTY },
  "prizes/PrizeSplitEditor.tsx": { sites: 1, why: PAGE },
  "reimbursements/ReimbursementAppeal.tsx": { sites: 1, why: EMPTY },
  "reimbursements/ReimbursementClaim.tsx": { sites: 2, why: "The claim status line is the page; the saved/unsaved line mounts empty and is filled later." },
  "reimbursements/ReimbursementRequest.tsx": { sites: 1, why: EMPTY },
  "shortLinks/ShortLinkCard.tsx": { sites: 1, why: EMPTY },
  "stagedForms/StageForm.tsx": { sites: 2, why: EMPTY },
  "ticketing/MemberOrderDetail.tsx": { sites: 1, why: EMPTY },
  "ticketing/TicketManageActions.tsx": { sites: 1, why: EMPTY },
  "ticketing/TicketShopPicker.tsx": { sites: 1, why: PAGE },
  "ticketing/TransferCard.tsx": { sites: 1, why: "An offer already sent is the page; a new offer or a cancel changes the node, which is read." },
};

it("mounts every events status region before its message", () => {
  const prefix = "features/events/";
  const all = conditionalStatusSites(join(process.cwd(), "src"), file => !file.startsWith(prefix));
  const found = Object.fromEntries(Object.entries(all).map(([file, sites]) => [file.slice(prefix.length), sites]));
  expect(found).toEqual(Object.fromEntries(Object.entries(REVIEWED).map(([file, row]) => [file, row.sites])));
});

/**
 * Samples are module-level snippets. A `return` needs a function, so those are wrapped in `function A() { … }`. The
 * wrapper is itself a boundary and is never counted: a component's root return gives 0 (the first negative sample).
 */
const inFunction = (body: string) => `function A() {\n${body}\n}`;

// line-web-02-r6 F1, r7 F1 and r8 F1: each sample is a status node mounted together with its message. The r8 samples
// (a statement before `return`, nested braces or a JSX prop before the role, two-deep parentheses, a `case`) gave 0
// with the regex the AST scanner replaced.
it.each([
  ["nested in a wrapper", `cond ? <div className="x"><p role="status">{msg}</p></div> : null`],
  ["else branch", `cond ? null : <p role="status">{msg}</p>`],
  ["fragment", `cond ? <><p role="status">{msg}</p></> : null`],
  ["early return in a wrapper", inFunction(`if (done) return <div className="grid gap-4">\n  <PageHeader title={title} />\n  <p role="status">{msg}</p>\n</div>`)],
  ["reverted r5 site 1", inFunction(`if (repaired) return <div role="status">{msg}</div>`)],
  ["reverted r5 && site", `{pending && (\n  <span role="status">{label}</span>)}`],
  ["braced early return", inFunction(`if (done) {\n  return <p role="status">{msg}</p>;\n}`)],
  ["else block", inFunction(`if (busy) {\n  return null;\n} else {\n  return <div><p role="status">{msg}</p></div>;\n}`)],
  ["statement before return", inFunction(`if (done) {\n  const n = 1;\n  return <p role="status">{msg}</p>;\n}`)],
  ["nested braces before the role", inFunction(`if (done) return <Modal footer={<b onClick={close}>{label}</b>}><p role="status">{msg}</p></Modal>;`)],
  ["role inside a JSX prop", inFunction(`if (done) return <Layout body={<p role="status">{msg}</p>} />;`)],
  ["two-deep parentheses", inFunction(`if (a(b(c))) {\n  return <p role="status">{msg}</p>;\n}`)],
  ["case clause", inFunction(`switch (s) {\n  case "done": return <p role="status">{msg}</p>;\n}`)],
  ["braced string value", `cond ? <p role={"status"}>{msg}</p> : null`],
  // aud-a11y-r2 F4: the class, not one spelling.
  ["computed role", `cond ? <p role={error ? "alert" : "status"}>{msg}</p> : null`],
  ["aria-live mounted with its text", `pin ? <p aria-live="polite">{pin}</p> : null`],
  ["after an early return null", inFunction(`if (!preview) return null;\nreturn <section><p role="status">{preview.count}</p></section>;`)],
  ["root of a component this file mounts conditionally", `function Result() { return <div role="status">{msg}</div>; }\nconst a = done ? <Result /> : null;`],
])("flags a status node mounted with its message: %s", (_name, source) => {
  expect(countConditionalStatus(source)).toBe(1);
});

it.each([
  ["component root", `export function A() {\n  return <p role="status">{text}</p>;\n}`],
  ["always-mounted node", `const status = <p role="status" className={done ? undefined : "sr-only"}>{done ? msg : null}</p>;`],
  ["object-literal property", `const body = { kind: "rows", rows: <p role="status">{n}</p> };`],
  ["list item", `items.map(item => <p role="status">{item}</p>)`],
  ["comment", `// cond ? <p role="status">`],
  ["the LiveStatus fix", `cond ? <LiveStatus>{msg}</LiveStatus> : null`],
  ["an alert", `cond ? <p role={error ? "alert" : undefined} aria-live="assertive">{msg}</p> : null`],
  ["root of a component mounted always", `function Result() { return <div role="status">{msg}</div>; }\nconst a = <Result />;`],
])("does not flag a status node that exists before its message: %s", (_name, source) => {
  expect(countConditionalStatus(source)).toBe(0);
});
