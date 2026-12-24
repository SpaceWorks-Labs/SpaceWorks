import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Makerspace } from "./StaffPanels";
import { MakerspaceGeofenceSettings } from "./MakerspaceGeofenceSettings";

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
