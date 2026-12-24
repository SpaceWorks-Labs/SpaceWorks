// @vitest-environment node
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { expect, it } from "vitest";

/**
 * screens-06-r2 F4: when the last row of page 2 goes, the server answers 404 for that page. A list that keeps its page
 * in state and shows a pager must therefore step back (`useStepBackPage`, or `usePaginatedQuery`, which does it), or
 * the person is left on an error without a pager. The files below did not do so when this guard landed; the list may only shrink.
 */
const NOT_YET: string[] = [
  "components/card-designer/HistoryPanel.tsx",
  "features/staff/BookableSpaceForm.tsx",
  "features/staff/OrganizationHoursBankEditor.tsx",
];
/** Files that match the search but have no page that can go away. */
const REVIEWED: Record<string, string> = {
  "features/staff/eventProgramme/AdmissionWorkspace.tsx": "`page` picks a step of one configuration, not a page of rows.",
  "features/staff/eventCredentials/BulkCertificates.tsx": "The failures of one finished batch; the page is a part of the batch answer.",
};

const SRC = join(process.cwd(), "src");
function screens(folder: string): string[] {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    if (entry.isDirectory()) return screens(path);
    return entry.name.endsWith(".tsx") && !entry.name.includes(".test.") ? [path] : [];
  });
}

it("every list that pages by hand steps back when its page is gone", () => {
  const found = screens(SRC).filter((file) => {
    const code = readFileSync(file, "utf8");
    return /<(?:Pagination|PagePager|MembershipPagination)\b/.test(code) && /const \[\w*[pP]age, set\w+\] = useState(?:<number>)?\(1\)/.test(code)
      && !/useStepBackPage\(|usePaginatedQuery/.test(code);
  }).map((file) => relative(SRC, file).replaceAll("\\", "/"));
  const known = [...NOT_YET, ...Object.keys(REVIEWED)];
  expect(found.filter((file) => !known.includes(file)), "add useStepBackPage(query, page, setPage) after the query").toEqual([]);
  expect(known.filter((file) => !found.includes(file)), "fixed: take it off the list").toEqual([]);
});
