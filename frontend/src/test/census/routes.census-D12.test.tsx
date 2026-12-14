import { expect, it } from "vitest";
import { registerRouteCensus } from "./render.census-D12";
import { operationFor } from "./schema.census-D12";

it.each([
  ["GET", "/admin/events/1/sponsors"],
  ["POST", "/admin/events/1/sponsors"],
  ["PATCH", "/admin/events/1/sponsors/2"],
  ["DELETE", "/admin/events/1/sponsors/2"],
  ["POST", "/public/hosting/requests/resend-confirmation"],
  ["GET", "/member/projects/1/invitations"],
  ["DELETE", "/member/projects/1/invitations/2"],
  ["GET", "/admin/makerspaces/1/showcase/hides/2"],
  ["GET", "/admin/makerspace/1/presence-sessions/my-screen-privacy"],
  ["PATCH", "/admin/makerspace/1/presence-sessions/my-screen-privacy"],
  ["GET", "/notifications/broadcasts/1/recipient-preview"],
  ["GET", "/notifications/broadcasts/1/history"],
  ["GET", "/admin/makerspaces/1/quizzes/2/attempts/export"],
  ["GET", "/admin/machines/1/required-quiz"],
  ["PATCH", "/admin/machines/1/required-quiz"],
  ["GET", "/event-checkin-stations/11111111-1111-4111-8111-111111111111/session"],
  ["GET", "/admin/makerspaces/1/machine-bookings"],
  ["GET", "/admin/platform/spaces/1/module-purge"],
  ["POST", "/admin/platform/spaces/1/module-purge"],
  ["GET", "/admin/makerspace/1/modules/uninstall"],
  ["GET", "/admin/makerspace/1/reports/event-attendance/export/estimate"],
  ["POST", "/admin/makerspace/1/reports/event-attendance/export/jobs"],
])("declares %s %s in the integrated route contract", (method, path) => {
  expect(operationFor(path, method).operation.responses).toBeDefined();
});

registerRouteCensus("central");
