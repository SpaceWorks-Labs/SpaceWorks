// @vitest-environment node
import { join } from "node:path";
import { expect, it } from "vitest";
import { conditionalStatusSites, countConditionalStatus } from "../../test/liveRegionScan";

/** Reviewed exceptions, each with its reason. May only shrink. The rest of `src/` is held by `test/liveRegions.guard`. */
const REVIEWED: Record<string, { sites: number; why: string }> = {
  "eventPresentation/CertificateVerificationPage.tsx": { sites: 1, why: "An sr-only node mounts in the not-loaded branch "
    + "while the lookup runs and is filled when the lookup says the certificate is missing." },
  "eventPresentation/PhotoChoice.tsx": { sites: 1, why: "The node mounts empty with the open photo choices and is filled "
    + "after \"Save photo choices\" succeeds." },
  "hackathonGallery/GalleryPrivacy.tsx": { sites: 1, why: "The node mounts empty with the leader's fieldset and is filled "
    + "when items are unchecked." },
  "OrganizationEventAdmission.tsx": { sites: 1, why: "aud-a11y-r2 F4: the node is the root of a check the file mounts "
    + "conditionally, and it mounts empty; the repair message fills it later." },
  "peoplesChoice/PeoplesChoiceVoting.tsx": { sites: 1, why: "aud-a11y-r2 F4: after an early return, the node mounts empty "
    + "with the ballot and is filled by the vote notes." },
  "participation/CrewSignupPage.tsx": { sites: 1, why: "The node mounts empty with the sign-up form and is filled by the "
    + "Saved details prefill note." },
  "shortLinks/ShortLinkCard.tsx": { sites: 1, why: "The node mounts with the short link and is filled by the copy and "
    + "regenerate messages." },
  "stagedForms/StageForm.tsx": { sites: 1, why: "An sr-only node mounts with the open form and is filled when the Saved "
    + "details prefill fails." },
  "ticketing/TicketManageActions.tsx": { sites: 2, why: "aud-a11y-r2 F4: both sr-only nodes mount empty with their forms "
    + "and are filled by the transfer and change results." },
  "ticketing/TicketShopPicker.tsx": { sites: 1, why: "aud-a11y-r2 F4: the stepper's count exists before the buttons change "
    + "it; its first value is the page." },
  "ticketing/MemberOrderDetail.tsx": { sites: 1, why: "An sr-only node mounts with the loaded order and is filled after "
    + "\"Remind people to claim\" succeeds." },
};

it("mounts every events status region before its message", () => {
  const found = conditionalStatusSites(join(process.cwd(), "src", "features", "events"));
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
