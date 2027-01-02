import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { memberRequest, StructuredApiError } from "../../../lib/api";
import { MyCertificates } from "../certificates/MyCertificates";
import type { HolderCertificate } from "../certificates/certificateApi";
import { MemberAccountDeletion } from "../MemberAccountDeletion";

vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(),
  memberRequest: vi.fn<typeof memberRequest>(),
}));

const request = vi.mocked(memberRequest);
const outage = new StructuredApiError(503, { code: "service_unavailable", detail: "The service is temporarily unavailable." });
const permission = new StructuredApiError(403, { code: "permission_denied", detail: "You cannot complete this action." });
const certificate: HolderCertificate = { id: 12, event_id: 2, event_title: "Workshop", event_date: "2026-10-01",
  issuer_name: "Lab", kind: "attendee", kind_title: "Attendance", award: "", status: "active", issued_at: "2026-10-01",
  revision: 1, serial: "ABCD", verifiable: true, verify_url: null, holder_name_public: false };

beforeEach(() => { request.mockReset(); });

it.each([
  ["account deletion", "/auth/account/deletion", '{"confirm":"DELETE"}'],
  ["certificate holder-name visibility", "/member/makerspaces/7/certificates/12/holder-name/", '{"show":true}'],
] as const)("offers Retry for the outage but not the permission refusal on %s", async (action, path, body) => {
  let writes = 0;
  request.mockImplementation(async (_url, init) => {
    if (init?.method === "POST") throw ++writes === 1 ? outage : permission;
    return action === "account deletion"
      ? { deletable: true, restorable: true, restore_reason: "Within archive window.", blockers: [], reauth: { required: false, methods: [] } }
      : [certificate];
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>{action === "account deletion"
    ? <MemberAccountDeletion slug="lab" onDeleted={vi.fn<() => void>()} />
    : <MyCertificates makerspaceId={7} />}</QueryClientProvider>);
  if (action === "account deletion") {
    fireEvent.change(await screen.findByLabelText("Type DELETE to confirm"), { target: { value: "DELETE" } });
    fireEvent.click(screen.getByRole("button", { name: "Delete account permanently" }));
  } else {
    fireEvent.click(await screen.findByRole("checkbox", { name: /Show my name/ }));
  }
  expect(await screen.findByText("The service is temporarily unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("You cannot complete this action.")).toBeVisible();
  expect(client.getMutationCache().getAll()[1].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual(Array.from({ length: 2 }, () => [path, { method: "POST", body }]));
});
