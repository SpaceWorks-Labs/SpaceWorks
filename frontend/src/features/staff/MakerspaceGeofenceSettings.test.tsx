import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Makerspace } from "./StaffPanels";
import { MakerspaceGeofenceSettings } from "./MakerspaceGeofenceSettings";

afterEach(() => { vi.restoreAllMocks(); });

it("explains the hard self check-in rule, GPS limits and the staff/kiosk alternative", () => {
  const space = { id: 7, geofence_enabled: false } as Makerspace;
  render(<QueryClientProvider client={new QueryClient()}>
    <MakerspaceGeofenceSettings makerspace={space} loading={false} />
  </QueryClientProvider>);
  expect(screen.getByText(/Self check-in requires a location inside the configured radius/)).toHaveTextContent(
    "Without a configured geofence, self check-in is unavailable. GPS can be spoofed. Staff or kiosk check-in is the alternative.",
  );
});

it("r3 F4: new settings from the server keep the typed radius and update the other fields", () => {
  const space = { id: 7, geofence_enabled: true, geofence_latitude: "12.9", geofence_longitude: "77.5", geofence_radius_m: 25 } as unknown as Makerspace;
  const client = new QueryClient();
  const view = (settings: Makerspace) => <QueryClientProvider client={client}><MakerspaceGeofenceSettings makerspace={space} settings={settings} loading={false} /></QueryClientProvider>;
  const { rerender } = render(view(space));
  fireEvent.change(screen.getByLabelText("Radius (metres)"), { target: { value: "40" } });
  rerender(view({ ...space, geofence_latitude: "13.1" } as unknown as Makerspace));
  expect(screen.getByLabelText("Radius (metres)")).toHaveValue(40);
  expect(screen.getByLabelText("Latitude")).toHaveValue("13.1");
});

it("a second save does not send back the old value while the reload is still out (screens-04-r3 F2)", async () => {
  const space = { id: 7, geofence_enabled: true, geofence_latitude: "12.9", geofence_longitude: "77.5", geofence_radius_m: 25 } as unknown as Makerspace;
  const sent: Record<string, unknown>[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (_url, init) => {
    const body = JSON.parse(String(init?.body));
    sent.push(body);
    return new Response(JSON.stringify({ ...space, ...body }), { status: 200, headers: { "Content-Type": "application/json" } });
  });
  // The page never gets newer settings: the reload does not answer.
  render(<QueryClientProvider client={new QueryClient()}><MakerspaceGeofenceSettings makerspace={space} settings={space} loading={false} /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Latitude"), { target: { value: "13.1" } });
  fireEvent.click(screen.getByRole("button", { name: /^Save/ }));
  await waitFor(() => expect(sent).toHaveLength(1));
  await waitFor(() => expect(screen.getByLabelText("Radius (metres)")).toBeEnabled());
  expect(screen.getByLabelText("Latitude")).toHaveValue("13.1");
  fireEvent.change(screen.getByLabelText("Radius (metres)"), { target: { value: "40" } });
  fireEvent.click(screen.getByRole("button", { name: /^Save/ }));
  await waitFor(() => expect(sent).toHaveLength(2));
  // Only what was changed goes out, so a colleague's value is never put back from an old page.
  expect(sent).toEqual([{ geofence_latitude: "13.1", geofence_longitude: "77.5" }, { geofence_radius_m: 40 }]);
});
