import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { useAdmissionAdmin } from "../../hackathonAdmission/useAdmissionAdmin";
import { useDeposits, useMissingTeamCharges, usePrizeAwardActions, usePrizeClaims, usePrizeOutcomes } from "../hackmoneyApi";
import { usePairwise } from "../pairwiseApi";
import { usePeoplesChoice, usePeoplesChoiceBallots, usePeoplesChoicePayouts } from "../peoplesChoiceApi";

// UIEB-EP: prize money, deposits, team charges, people's choice, pairwise rounds and admission commands. Every write is
// a versioned, idempotent command that reloads what it changed; a refusal (prize_locked, payout_exists, stale_version)
// keeps its code and sentence and reloads nothing. Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const scope = { makerspaceId: 2, eventId: 4, actorId: 9, context: "staff" };
function setup<T>(hook: () => T) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const spy = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { ...renderHook(hook, { wrapper }), spy };
}
const writes = () => api.staffRequest.mock.calls.filter(item => item[1]?.method);
const body = (index = 0) => JSON.parse(writes()[index][1].body);
const keyOf = (...tail: string[]) => ["hackathon-judging", "staff", 9, 2, 4, ...tail];
beforeEach(() => { api.staffRequest.mockReset(); api.staffRequest.mockResolvedValue({ results: [], count: 0, next: null, previous: null }); });

describe("prize awards", () => {
  it("splitting, fulfilling and forfeiting post to the award and reload payouts, outcomes, pool and claims", async () => {
    const hook = setup(() => usePrizeAwardActions(scope));
    await act(async () => { await hook.result.current.split.mutateAsync({ awardId: 3, shares: [{ member_id: 1, amount: "50" }] }); });
    await act(async () => { await hook.result.current.fulfil.mutateAsync({ awardId: 3, fields: { method: "handed_over", happened_on: "2026-12-01" } }); });
    await act(async () => { await hook.result.current.forfeit.mutateAsync({ awardId: 3, note: "no show", shareId: 8 }); });
    expect(writes().map(item => String(item[0]))).toEqual(["/admin/events/4/prize-awards/3/split/", "/admin/events/4/prize-awards/3/fulfil/", "/admin/events/4/prize-awards/3/forfeit/"]);
    expect(body(2)).toMatchObject({ note: "no show", share_id: 8 });
    for (const tail of ["prize-payouts", "prize-outcomes", "prize-pool", "prize-claims"]) expect(hook.spy).toHaveBeenCalledWith({ queryKey: keyOf(tail) });
  });
  it("every command carries an operation id that is echoed as its idempotency key", async () => {
    const hook = setup(() => usePrizeAwardActions(scope));
    await act(async () => { await hook.result.current.fulfil.mutateAsync({ awardId: 3, fields: { method: "other", happened_on: "2026-12-01" } }); });
    expect(writes()[0][1].headers["Idempotency-Key"]).toBe(body().operation_id);
  });
  it("a prize that is locked keeps its code so the screen can name the cause, and reloads nothing", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "A published result awards this prize.", code: "prize_locked" }));
    const hook = setup(() => usePrizeAwardActions(scope));
    await act(async () => { await hook.result.current.split.mutateAsync({ awardId: 3, shares: [] }).catch(() => undefined); });
    await waitFor(() => expect((hook.result.current.split.error as StructuredApiError).code).toBe("prize_locked"));
    expect(hook.result.current.split.error?.message).toBe("A published result awards this prize.");
    expect(hook.spy).not.toHaveBeenCalled();
  });
  it("revealing payee details returns them once and reloads nothing; verifying reloads the claims", async () => {
    const hook = setup(() => usePrizeClaims(scope, false));
    await act(async () => { await hook.result.current.reveal.mutateAsync({ shareId: 8, version: 2, reason: "pay_winner" }); });
    expect(body()).toMatchObject({ reason_code: "pay_winner", expected_version: 2 });
    expect(hook.spy).not.toHaveBeenCalled();
    await act(async () => { await hook.result.current.verify.mutateAsync({ shareId: 8, version: 2 }); });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: keyOf("prize-claims") });
  });
  it("resolving an outcome reloads outcomes and the pool", async () => {
    const hook = setup(() => usePrizeOutcomes(scope, false));
    await act(async () => { await hook.result.current.resolve.mutateAsync({ id: 5, fields: { outcome: "waived", happened_on: "2026-12-01" } }); });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: keyOf("prize-pool") });
  });
});

describe("deposits and team charges", () => {
  it("settling deposits sends the programme options version and reloads the options", async () => {
    api.staffRequest.mockResolvedValue({ settled: 2 });
    const hook = setup(() => useDeposits(scope, false));
    await act(async () => { await hook.result.current.settle.mutateAsync(7); });
    expect(body()).toMatchObject({ expected_version: 7 });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: keyOf("programme-options") });
  });
  it("a stale options version keeps its code and reloads nothing", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "The options changed.", code: "stale_version" }));
    const hook = setup(() => useDeposits(scope, false));
    await act(async () => { await hook.result.current.settle.mutateAsync(7).catch(() => undefined); });
    await waitFor(() => expect((hook.result.current.settle.error as StructuredApiError).code).toBe("stale_version"));
    expect(hook.spy).not.toHaveBeenCalled();
  });
  it("raising a missing team charge posts for that team and reloads the missing list", async () => {
    const hook = setup(() => useMissingTeamCharges(scope, false));
    await act(async () => { await hook.result.current.raise.mutateAsync(12); });
    expect(String(writes()[0][0])).toBe("/admin/events/4/team-charges/12/raise/");
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: keyOf("team-charges-missing") });
  });
});

describe("people's choice, pairwise rounds and admission commands", () => {
  it("saving settings patches with the version and reloads; publishing reloads", async () => {
    const hook = setup(() => usePeoplesChoice(scope));
    await act(async () => { await hook.result.current.save.mutateAsync({ version: 3, fields: { enabled: true } }); });
    expect(writes()[0][1].method).toBe("PATCH");
    await act(async () => { await hook.result.current.publish.mutateAsync(4); });
    expect(String(writes()[1][0])).toBe("/admin/events/4/peoples-choice/publish/");
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: keyOf("peoples-choice") });
  });
  it("voiding a ballot sends the reason and reloads; recording a payout reloads the judging data", async () => {
    const ballots = setup(() => usePeoplesChoiceBallots(scope, 1));
    await act(async () => { await ballots.result.current.voidBallot.mutateAsync({ handle: "h1", version: 2, reason: "duplicate" }); });
    expect(body()).toMatchObject({ reason: "duplicate", expected_version: 2 });
    const payouts = setup(() => usePeoplesChoicePayouts(scope));
    await act(async () => { await payouts.result.current.record.mutateAsync({ amount: "10" }); });
    expect(payouts.spy).toHaveBeenCalledWith({ queryKey: keyOf() });
  });
  it("a pairwise answer reloads the judge's state even when it fails, because the cursor version moves", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "Your place moved.", code: "stale_version" }));
    const hook = setup(() => usePairwise(scope, false));
    await act(async () => { await hook.result.current.act.mutateAsync({ round: 6, action: "compare", version: 1 }).catch(() => undefined); });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: keyOf("pairwise") });
  });
  it("an admission command goes to the event and reloads the admission queue", async () => {
    const hook = setup(() => useAdmissionAdmin(4));
    await act(async () => { await hook.result.current.action.mutateAsync({ suffix: "/applications/3/withdraw/", body: { expected_version: 1 } }); });
    expect(String(writes()[0][0])).toBe("/admin/events/4/applications/3/withdraw/");
    expect(hook.spy).toHaveBeenCalled();
  });
});
