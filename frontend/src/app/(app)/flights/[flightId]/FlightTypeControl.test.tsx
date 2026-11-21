import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const setFlightTypeMock = vi.fn();
vi.mock("./actions", () => ({
  setFlightType: (...args: unknown[]) => setFlightTypeMock(...args),
}));

const { default: FlightTypeControl } = await import("./FlightTypeControl");

describe("FlightTypeControl", () => {
  beforeEach(() => {
    setFlightTypeMock.mockReset();
  });

  it("starts with the flight's current type", () => {
    render(<FlightTypeControl flightId="f-1" flightType="application" />);
    expect(screen.getByLabelText("Flight type")).toHaveValue("application");
  });

  it("sends the chosen type and shows the reprocess it started", async () => {
    setFlightTypeMock.mockResolvedValue({ error: null, runId: "run-9", status: "pending" });
    const user = userEvent.setup();
    render(<FlightTypeControl flightId="f-1" flightType="application" />);

    await user.selectOptions(screen.getByLabelText("Flight type"), "reconnaissance");
    await user.click(screen.getByRole("button", { name: "Change" }));

    await waitFor(() => expect(screen.getByText(/Reprocessing the flight log \(pending\)/)).toBeInTheDocument());
    const [flightId, , formData] = setFlightTypeMock.mock.calls[0];
    expect(flightId).toBe("f-1");
    expect((formData as FormData).get("flight_type")).toBe("reconnaissance");
    expect(screen.getByRole("button", { name: "Applying..." })).toBeDisabled();
  });

  it("shows an error from the action", async () => {
    setFlightTypeMock.mockResolvedValue({ error: "Changing the flight type failed.", runId: null, status: null });
    const user = userEvent.setup();
    render(<FlightTypeControl flightId="f-1" flightType="reconnaissance" />);
    await user.click(screen.getByRole("button", { name: "Change" }));
    await waitFor(() => expect(screen.getByText("Changing the flight type failed.")).toBeInTheDocument());
  });
});
