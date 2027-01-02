import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { clearAccessToken, setAccessToken } from "../../lib/api/sessionTokens";
import { indexHelp, searchHelp } from "./helpSearch";
import type { HelpArticle } from "./helpTypes";
import { useHelpReader } from "./useHelpReader";

const { fetchMe, refreshAccessToken } = vi.hoisted(() => ({ fetchMe: vi.fn(), refreshAccessToken: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), fetchMe, refreshAccessToken }));

const jwt = (id: number) => `h.${btoa(JSON.stringify({ user_id: id })).replace(/=/g, "")}.s`;
const article = (slug: string, title: string, body: string): HelpArticle => ({ slug, title, keywords: ["kw"], summary: "sum", body }) as unknown as HelpArticle;

beforeEach(() => { fetchMe.mockReset(); refreshAccessToken.mockReset().mockResolvedValue(false); });
afterEach(() => { void clearAccessToken("person"); vi.restoreAllMocks(); });

describe("help line-web-02 r2 regressions", () => {
  it("P8-F2 shows the public view at once after the session is cleared", async () => {
    fetchMe.mockResolvedValue({ id: 1, kind: "person", makerspaces: [{ actions: ["manage_makerspace"] }] });
    setAccessToken(jwt(1), "person");
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
    const { result } = renderHook(() => useHelpReader(false), { wrapper });
    await waitFor(() => expect(result.current.reader.signedIn).toBe(true));
    expect(result.current.reader.actions.has("manage_makerspace")).toBe(true);
    await clearAccessToken("person");
    await waitFor(() => expect(result.current.reader.signedIn).toBe(false));
    expect(result.current.reader.actions.size).toBe(0);
    expect(client.getQueryCache().getAll().some(query => query.queryKey.includes("1"))).toBe(true);
  });

  it("P7-F14 tokenises each article once across searches", () => {
    const articles = [article("a", "Laser cutter", "Cut sheet material safely"), article("b", "Borrowing tools", "Check items out at the desk")];
    expect(searchHelp(articles, "laser").map(item => item.slug)).toEqual(["a"]);
    const normalize = vi.spyOn(String.prototype, "normalize");
    expect(searchHelp(articles, "borrow").map(item => item.slug)).toEqual(["b"]);
    expect(searchHelp(articles, "desk").map(item => item.slug)).toEqual(["b"]);
    expect(indexHelp(articles)).toHaveLength(2);
    // Only the query words are folded on later searches; no article is tokenised again.
    expect(normalize.mock.calls.length).toBeLessThanOrEqual(2);
  });
});
