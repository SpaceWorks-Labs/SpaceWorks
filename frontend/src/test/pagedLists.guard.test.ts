// @vitest-environment node
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { expect, it } from "vitest";

/**
 * screens-06-r2 F4, r3 F1: when the last row of page 2 goes, the server answers 404 for that page. A list that keeps its page
 * in state and shows a pager must therefore step back (`useStepBackPage`; `usePaginatedQuery` and `ListLayout` do it), or
 * the person is left on an error without a pager.
 */
/** Files that match the search but have no page that can go away. */
const REVIEWED: Record<string, string> = {
  "features/discover/spaces/SpacesDirectory.tsx": "Every space is loaded at once; `pageOf` never shows a page past the last one.",
  "features/staff/eventCredentials/BulkCertificates.tsx": "The failures of one finished batch; the page is a part of the batch answer.",
};

const SRC = join(process.cwd(), "src");
function screens(folder: string): string[] {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    if (entry.isDirectory()) return ["test", "generated"].includes(entry.name) ? [] : screens(path);
    return /\.tsx?$/.test(entry.name) && !/\.(?:test|spec|d)\.|^LayoutGalleryExamples/.test(entry.name) ? [path] : [];
  });
}

/** Lists whose own hook, in another file, steps back; checked by hand. */
const HOOK_ELSEWHERE: Record<string, string> = {
  "features/staff/panels/RequestQueues.tsx": "Each queue is a usePaginatedQuery in the queues hook.",
  "features/staff/panels/StockTransferPanel.tsx": "useStockTransfer is a usePaginatedQuery.",
  "features/staff/panels/useQrBatchBuilder.ts": "QrTools gives the batches query to ListLayout.",
};
const PAGED = [/<(?:Pagination|PagePager|MembershipPagination)\b(?=[\s\S]*const \[\w*[pP]age, set\w+\] = useState)/, // drawn next to its own state
  /const \[\w*[pP]age, set\w+\] = useState(?:<number>)?\(1\)/, // state, also in a hook, drawn by any pager
  /useUrlListState\(\{[^}]*\bpage:/, /[pP]arams\.get\("\w*page"\)/, // in the address
  /useState\(\{[^}]*\bpage: 1\b/, // inside an object
  /<ListLayout\b[\s\S]*\bpagination=/];
const STEPS_BACK = /useStepBackPage\(|usePaginatedQuery/;
/** `ListLayout` steps back by itself when it gets the page's query, so it must get it, also before there is data. */
const givesQuery = (code: string) => /<ListLayout\b/.test(code) && /\bpagination=\{(?:[^{}]*\{)?[\s\S]{0,400}?\bquery(?::(?! null\b)|,| \})/.test(code);
const heldBack = (code: string) => /\bpagination=\{[^{}]*\b(?:data|count)\b[^{}]*\{/.test(code);
export const strands = (code: string) => heldBack(code) || (PAGED.some((way) => way.test(code)) && !STEPS_BACK.test(code) && !givesQuery(code));

it("every list that pages by hand steps back when its page is gone", () => {
  const files = screens(SRC).filter((file) => strands(readFileSync(file, "utf8"))).map((file) => relative(SRC, file).replaceAll("\\", "/"));
  const known = Object.keys({ ...REVIEWED, ...HOOK_ELSEWHERE });
  expect(files.filter((file) => !known.includes(file)), "give ListLayout the page's query, or add useStepBackPage(query, page, setPage)").toEqual([]);
  expect(known.filter((file) => !files.includes(file)), "gone or fixed: take it off the reviewed lists").toEqual([]);
});

it.each([
  ["a pager beside its state", 'const [page, setPage] = useState(1); <PagePager page={page} />', true],
  ["a pager with another name", 'const [grantPage, setGrantPage] = useState(1); <EventPanelPager page={grantPage} />', true],
  ["a page in a hook", 'export function useRows() { const [page, setPage] = useState(1); return useQuery(x); }', true],
  ["a page in the address", 'const list = useUrlListState({ q: "", page: "1" }); <Pagination page={list.page} />', true],
  ["a page read from the address", 'const page = Number(params.get("wo_page")) || 1;', true],
  ["a page inside an object", 'const [at, setAt] = useState({ page: 1, tab }); <Rows />', true],
  ["a ListLayout without the query", '<ListLayout pagination={{ page, pageSize: 24, count, onChange: setPage, query: null }} />', true],
  ["a ListLayout with its pager held back", '<ListLayout pagination={rows.data ? { page, count: rows.data.count, query: rows } : undefined} />', true],
  ["a ListLayout with the query", 'const [page, setPage] = useState(1); <ListLayout pagination={{ page, pageSize: 24, count: rows.data?.count ?? 0, onChange: setPage, query: rows }} />', false],
  ["a list that steps back", 'const [page, setPage] = useState(1); useStepBackPage(rows, page, setPage); <PagePager />', false],
  ["a page editor", 'const [page, setPage] = useState(saved);', false],
])("judges %s", (_name, code, expected) => { expect(strands(code)).toBe(expected); });
